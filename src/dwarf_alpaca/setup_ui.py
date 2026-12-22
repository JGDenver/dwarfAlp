"""Browser setup page for the settings people change in the field.

Served at ``/setup`` (the Alpaca server setup URL). It edits a short list of keys
in the YAML file the server was started with and can restart the service so they
take effect. Everything else in the file, comments included, is left alone.
"""

from __future__ import annotations

import asyncio
import ipaddress
import os
import re
import shlex
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

import structlog
import yaml
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from . import __version__
from .config.settings import Settings
from .config.yaml_loader import load_yaml_settings
from .dwarf.session import get_session

logger = structlog.get_logger(__name__)

router = APIRouter()

_MODELS = ("dwarf2", "dwarf3", "dwarfmini", "draco", "dracosho")


@dataclass(frozen=True)
class SetupField:
    key: str
    label: str
    kind: str  # ip | ip_optional | choice | bool | float_optional | timezone_optional
    group: str
    help: str = ""
    choices: tuple[str, ...] = ()
    minimum: Optional[float] = None
    maximum: Optional[float] = None


FIELDS: tuple[SetupField, ...] = (
    SetupField(
        "dwarf_ap_ip",
        "Wi-Fi address of the DWARF",
        "ip",
        "Connection",
        "The address the DWARF has on Wi-Fi. 192.168.88.1 on the DWARF's own hotspot.",
    ),
    SetupField(
        "dwarf_usb_ip",
        "USB address of the DWARF",
        "ip_optional",
        "Connection",
        "Used first when the USB cable answers; Wi-Fi is the fallback. A DWARF mini "
        "answers at 10.10.10.1. Leave empty to use Wi-Fi only.",
    ),
    SetupField(
        "dwarf_device_model",
        "DWARF model",
        "choice",
        "Connection",
        choices=_MODELS,
    ),
    SetupField(
        "site_latitude",
        "Latitude",
        "float_optional",
        "Observing site",
        "Decimal degrees, north positive. Leave empty when you travel: the site then "
        "comes from PINS / N.I.N.A. each time the mount connects.",
        minimum=-90.0,
        maximum=90.0,
    ),
    SetupField(
        "site_longitude",
        "Longitude",
        "float_optional",
        "Observing site",
        "Decimal degrees, east positive. Leave empty when you travel.",
        minimum=-180.0,
        maximum=180.0,
    ),
    SetupField(
        "timezone_name",
        "Time zone",
        "timezone_optional",
        "Observing site",
        "For example Europe/Berlin. Leave empty to follow this computer's time zone.",
    ),
    SetupField(
        "wide_camera_enabled",
        "Wide-angle camera as Alpaca camera 1",
        "bool",
        "Features",
        "Experimental. Needed to guide with the wide camera.",
    ),
    SetupField(
        "pulse_guide_enabled",
        "Accept guide pulses",
        "bool",
        "Features",
        "Experimental. Guide pulses become slow joystick moves.",
    ),
    SetupField(
        "pulse_guide_joystick_rate",
        "Guide pulse rate",
        "float_optional",
        "Features",
        "MoveAxis scale; 0.03 is about 52 arcsec/s on a DWARF mini. Empty = default.",
        minimum=0.001,
        maximum=1.0,
    ),
    SetupField(
        "ring_light_off",
        "Turn the ring light off on connect",
        "bool",
        "Lights",
    ),
    SetupField(
        "battery_indicator_off",
        "Turn the battery indicator off on connect",
        "bool",
        "Lights",
    ),
    SetupField(
        "delete_astro_session_after_download",
        "Delete each capture from the DWARF after download",
        "bool",
        "Storage",
        "Frees the DWARF's storage, but the frames then exist only where your "
        "imaging software saved them.",
    ),
)

_FIELDS_BY_KEY = {field.key: field for field in FIELDS}

_settings: Optional[Settings] = None
_config_path: Optional[Path] = None


def configure_setup(settings: Settings, config_path: Optional[str | Path]) -> None:
    global _settings, _config_path
    _settings = settings
    _config_path = Path(config_path).expanduser() if config_path else None


class SetupValueError(ValueError):
    def __init__(self, key: str, message: str) -> None:
        super().__init__(message)
        self.key = key


def normalize_value(field: SetupField, raw: Any) -> Any:
    """Validate one submitted value. ``None`` means "remove the key from the file"."""
    if field.kind == "bool":
        if isinstance(raw, bool):
            return raw
        raise SetupValueError(field.key, "must be on or off")

    text = "" if raw is None else str(raw).strip()
    if field.kind in ("ip", "ip_optional"):
        if not text:
            if field.kind == "ip":
                raise SetupValueError(field.key, "an address is required")
            return None
        try:
            return str(ipaddress.IPv4Address(text))
        except ValueError:
            raise SetupValueError(field.key, "not a valid IPv4 address, e.g. 10.10.10.1") from None
    if field.kind == "choice":
        if text not in field.choices:
            raise SetupValueError(field.key, "not one of: " + ", ".join(field.choices))
        return text
    if field.kind == "float_optional":
        if not text:
            return None
        try:
            number = float(text.replace(",", "."))
        except ValueError:
            raise SetupValueError(field.key, "not a number") from None
        if field.minimum is not None and number < field.minimum:
            raise SetupValueError(field.key, f"must be at least {field.minimum:g}")
        if field.maximum is not None and number > field.maximum:
            raise SetupValueError(field.key, f"must be at most {field.maximum:g}")
        return number
    if field.kind == "timezone_optional":
        if not text:
            return None
        try:
            ZoneInfo(text)
        except Exception:
            raise SetupValueError(field.key, "unknown time zone, e.g. America/New_York") from None
        return text
    raise SetupValueError(field.key, "unsupported field")


def _format_yaml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)
    return str(value)


def update_yaml_text(text: str, changes: dict[str, Any]) -> str:
    """Set or remove top-level keys, keeping every other line and comment."""
    lines = text.splitlines()
    for key, value in changes.items():
        active = re.compile(rf"^{re.escape(key)}\s*:")
        commented = re.compile(rf"^#\s*{re.escape(key)}\s*:")
        active_at = [i for i, line in enumerate(lines) if active.match(line)]
        if value is None:
            for i in active_at:
                lines[i] = "# " + lines[i]
            continue
        new_line = f"{key}: {_format_yaml_value(value)}"
        if active_at:
            lines[active_at[0]] = new_line
            for i in reversed(active_at[1:]):
                del lines[i]
            continue
        commented_at = [i for i, line in enumerate(lines) if commented.match(line)]
        if commented_at:
            lines[commented_at[-1]] = new_line
        else:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(new_line)
    return "\n".join(lines) + "\n"


def _read_file_values() -> dict[str, Any]:
    if _config_path is None or not _config_path.exists():
        return {}
    with _config_path.open("r", encoding="utf-8") as stream:
        data = yaml.safe_load(stream) or {}
    return data if isinstance(data, dict) else {}


def save_changes(changes: dict[str, Any]) -> None:
    """Write validated changes; the file is replaced only if it still loads."""
    if _config_path is None:
        raise RuntimeError("The server was started without a settings file.")
    original = _config_path.read_text(encoding="utf-8") if _config_path.exists() else ""
    updated = update_yaml_text(original, changes)
    _config_path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=_config_path.parent, prefix=".settings-", suffix=".yaml")
    temp_path = Path(temp_name)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(updated)
        load_yaml_settings(Settings(), temp_path)
        if original:
            _config_path.with_name(_config_path.name + ".bak").write_text(original, encoding="utf-8")
        os.replace(temp_path, _config_path)
    finally:
        temp_path.unlink(missing_ok=True)


async def _reachable(host: Optional[str], port: int, timeout: float = 1.5) -> Optional[bool]:
    if not host:
        return None
    try:
        _reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    except (OSError, asyncio.TimeoutError):
        return False
    writer.close()
    return True


def _json_value(value: Any) -> Any:
    return value if isinstance(value, (bool, int, float, str)) or value is None else str(value)


async def build_state() -> dict[str, Any]:
    settings = _settings or Settings()
    file_values = _read_file_values()
    fields = []
    pending = False
    for field in FIELDS:
        running = _json_value(getattr(settings, field.key, None))
        saved = _json_value(file_values[field.key]) if field.key in file_values else None
        in_file = field.key in file_values
        if in_file and saved != running:
            pending = True
        fields.append(
            {
                "key": field.key,
                "label": field.label,
                "kind": field.kind,
                "group": field.group,
                "help": field.help,
                "choices": list(field.choices),
                "value": saved if in_file else (running if field.kind in ("bool", "choice", "ip") else None),
                "running": running,
                "inFile": in_file,
            }
        )
    session = await get_session()
    link = session.get_link_state()
    wifi_ok, usb_ok = await asyncio.gather(
        _reachable(settings.dwarf_ap_ip, settings.dwarf_ws_port),
        _reachable(settings.dwarf_usb_ip, settings.dwarf_ws_port),
    )
    return {
        "version": __version__,
        "configPath": str(_config_path) if _config_path else None,
        "writable": bool(_config_path and os.access(_config_path.parent, os.W_OK)),
        "restartPending": pending,
        "canRestart": bool((settings.setup_restart_command or "").strip()),
        "fields": fields,
        "status": {
            "link": link,
            "wifi": {"host": settings.dwarf_ap_ip, "reachable": wifi_ok},
            "usb": {"host": settings.dwarf_usb_ip, "reachable": usb_ok},
        },
    }


def _require_json(request: Request) -> None:
    # A plain cross-site form cannot send this content type, so another web page
    # cannot change settings behind the user's back.
    if "application/json" not in request.headers.get("content-type", ""):
        raise HTTPException(status_code=415, detail="application/json required")


@router.get("/setup", response_class=HTMLResponse, include_in_schema=False)
async def setup_page() -> HTMLResponse:
    return HTMLResponse(_PAGE, headers={"Cache-Control": "no-store"})


@router.get("/setup/api/state", include_in_schema=False)
async def setup_state() -> dict[str, Any]:
    return await build_state()


@router.post("/setup/api/save", include_in_schema=False)
async def setup_save(request: Request) -> dict[str, Any]:
    _require_json(request)
    payload = await request.json()
    values = payload.get("values") if isinstance(payload, dict) else None
    if not isinstance(values, dict):
        raise HTTPException(status_code=400, detail="values object required")
    changes: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for key, raw in values.items():
        field = _FIELDS_BY_KEY.get(key)
        if field is None:
            errors[str(key)] = "this setting cannot be changed here"
            continue
        try:
            changes[key] = normalize_value(field, raw)
        except SetupValueError as exc:
            errors[key] = str(exc)
    if errors:
        return {"saved": False, "errors": errors}
    try:
        await asyncio.to_thread(save_changes, changes)
    except Exception as exc:
        logger.warning("setup.save_failed", error=str(exc), error_type=type(exc).__name__)
        return {"saved": False, "errors": {"": f"Could not save: {exc}"}}
    logger.info("setup.saved", keys=sorted(changes))
    return {"saved": True, "errors": {}}


def _run_restart(command: list[str]) -> None:
    subprocess.Popen(  # noqa: S603 - command comes from the settings file, not the request
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


@router.post("/setup/api/restart", include_in_schema=False)
async def setup_restart(request: Request) -> dict[str, Any]:
    _require_json(request)
    settings = _settings or Settings()
    command = shlex.split(settings.setup_restart_command or "")
    if not command:
        return {"restarting": False, "error": "No restart command is configured."}
    logger.info("setup.restart_requested")

    async def _later() -> None:
        await asyncio.sleep(0.5)
        try:
            _run_restart(command)
        except Exception as exc:
            logger.warning("setup.restart_failed", error=str(exc))

    request.app.state.setup_restart_task = asyncio.create_task(_later())
    return {"restarting": True, "error": None}


_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>dwarfAlp setup</title>
<style>
:root{color-scheme:dark;--bg:#0d1320;--card:#161e2e;--line:#2a3550;--text:#e8edf6;--dim:#93a0b8;
--accent:#5fd0ea;--ok:#5fd38a;--bad:#f08a8a;--warn:#f0c674}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:640px;margin:0 auto;padding:16px 14px 110px}
h1{font-size:1.35rem;margin:8px 0 2px}
.sub{color:var(--dim);font-size:.85rem;margin-bottom:14px;word-break:break-all}
section{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin-bottom:14px}
h2{font-size:.8rem;letter-spacing:.08em;text-transform:uppercase;color:var(--dim);margin:0 0 10px}
.row{padding:8px 0;border-top:1px solid var(--line)}
.row:first-of-type{border-top:0;padding-top:0}
label{display:block;font-weight:600;margin-bottom:4px}
.help{color:var(--dim);font-size:.85rem;margin-top:4px}
input[type=text],select{width:100%;padding:10px;border-radius:8px;border:1px solid var(--line);
background:#0f1626;color:var(--text);font-size:1rem}
input:focus,select:focus{outline:2px solid var(--accent);outline-offset:1px}
.check{display:flex;gap:10px;align-items:flex-start}
.check input{width:22px;height:22px;margin-top:2px;accent-color:var(--accent);flex:none}
.check label{margin:0}
.err{color:var(--bad);font-size:.85rem;margin-top:4px}
.stat{display:flex;justify-content:space-between;gap:10px;padding:6px 0;border-top:1px solid var(--line)}
.stat:first-of-type{border-top:0}
.stat span:last-child{text-align:right}
.ok{color:var(--ok)}.bad{color:var(--bad)}.dim{color:var(--dim)}.warn{color:var(--warn)}
.bar{position:fixed;left:0;right:0;bottom:0;background:#0b111d;border-top:1px solid var(--line);padding:10px 14px}
.bar div{max-width:640px;margin:0 auto;display:flex;gap:10px}
button{flex:1;padding:13px;border-radius:10px;border:1px solid var(--line);background:#1d2942;
color:var(--text);font-size:1rem;font-weight:600}
button.primary{background:var(--accent);color:#06222b;border-color:var(--accent)}
button:disabled{opacity:.45}
#msg{min-height:1.4em;margin:0 0 10px}
</style>
</head>
<body>
<main>
<h1>dwarfAlp setup</h1>
<div class="sub" id="sub">Loading…</div>
<p id="msg" role="status"></p>
<section><h2>Status</h2><div id="status"></div>
<div class="help">Reachable means the DWARF answers at that address right now.</div></section>
<form id="form"></form>
</main>
<div class="bar"><div>
<button type="button" id="refresh">Refresh</button>
<button type="button" id="save" class="primary">Save</button>
<button type="button" id="restart">Restart</button>
</div></div>
<script>
const $=id=>document.getElementById(id);
let state=null;
function el(tag,attrs,text){const e=document.createElement(tag);
  for(const k in (attrs||{}))e.setAttribute(k,attrs[k]);if(text!==undefined)e.textContent=text;return e}
function msg(text,cls){const m=$("msg");m.textContent=text||"";m.className=cls||""}
function reach(r){return r===null?["not set","dim"]:r?["reachable","ok"]:["not reachable","bad"]}
function stat(name,value,cls){const d=el("div",{class:"stat"});d.append(el("span",{},name));
  d.append(el("span",{class:cls||""},value));return d}
function render(){
  $("sub").textContent="Version "+state.version+" · "+(state.configPath||"no settings file");
  const s=state.status,box=$("status");box.replaceChildren();
  const linkName=s.link.connected?(s.link.link==="usb"?"USB cable":"Wi-Fi")+" ("+s.link.host+")":"not connected";
  box.append(stat("Link in use",linkName,s.link.connected?"ok":"dim"));
  let r=reach(s.wifi.reachable);box.append(stat("Wi-Fi "+(s.wifi.host||""),r[0],r[1]));
  r=reach(s.usb.reachable);box.append(stat("USB "+(s.usb.host||""),r[0],r[1]));
  const form=$("form");form.replaceChildren();let group=null,sec=null;
  for(const f of state.fields){
    if(f.group!==group){group=f.group;sec=el("section");sec.append(el("h2",{},group));form.append(sec)}
    const row=el("div",{class:"row"});const id="f_"+f.key;
    if(f.kind==="bool"){const c=el("div",{class:"check"});const i=el("input",{type:"checkbox",id:id});
      i.checked=!!f.value;c.append(i);c.append(el("label",{for:id},f.label));row.append(c)}
    else{row.append(el("label",{for:id},f.label));let i;
      if(f.kind==="choice"){i=el("select",{id:id});for(const c of f.choices){const o=el("option",{value:c},c);
        if(c===f.value)o.selected=true;i.append(o)}}
      else{i=el("input",{type:"text",id:id,autocomplete:"off",autocapitalize:"off",spellcheck:"false",
        inputmode:f.kind.startsWith("ip")?"decimal":"text"});i.value=f.value===null?"":f.value}
      row.append(i)}
    if(f.help)row.append(el("div",{class:"help"},f.help));
    row.append(el("div",{class:"err",id:"e_"+f.key}));sec.append(row)}
  const off=!state.writable;$("save").disabled=off;$("restart").disabled=!state.canRestart;
  if(off)msg("Settings cannot be saved: the server was started without a writable settings file.","warn");
  else if(state.restartPending)msg("Saved settings differ from the running ones. Restart to apply them.","warn");
}
async function load(keep){try{const r=await fetch("setup/api/state",{cache:"no-store"});state=await r.json();
  if(!keep)msg("");render()}catch(e){msg("Cannot reach dwarfAlp.","bad")}}
async function post(path,body){const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},
  body:JSON.stringify(body||{})});return r.json()}
$("refresh").onclick=()=>load();
$("save").onclick=async()=>{const values={};
  for(const f of state.fields){const i=$("f_"+f.key);const v=f.kind==="bool"?i.checked:i.value.trim();
    const before=f.kind==="bool"?!!f.value:(f.value===null?"":String(f.value));
    if(v!==before)values[f.key]=v;$("e_"+f.key).textContent=""}
  if(!Object.keys(values).length){msg("Nothing changed.","ok");return}
  const res=await post("setup/api/save",{values});
  if(res.saved){await load(true);msg(state.restartPending?"Saved. Restart to apply the changes.":"Saved. Nothing changed.",
    state.restartPending?"warn":"ok")}
  else{for(const k in res.errors){const e=$("e_"+k);if(e)e.textContent=res.errors[k];else msg(res.errors[k],"bad")}
    if(!$("msg").textContent)msg("Not saved. Check the marked fields.","bad")}};
$("restart").onclick=async()=>{
  if(!confirm("Restart dwarfAlp? Connected equipment drops and must be reconnected in your imaging software."))return;
  const res=await post("setup/api/restart");if(!res.restarting){msg(res.error||"Restart failed.","bad");return}
  msg("Restarting…","warn");let tries=0;const t=setInterval(async()=>{tries++;
    try{const r=await fetch("setup/api/state",{cache:"no-store"});if(r.ok&&tries>3){clearInterval(t);state=await r.json();
      render();if(!state.restartPending)msg("Restarted. Reconnect your equipment.","ok")}}catch(e){}
    if(tries>40){clearInterval(t);msg("dwarfAlp did not come back. Check the service.","bad")}},1500)};
load();
</script>
</body>
</html>
"""
