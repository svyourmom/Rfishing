#!/usr/bin/env python3
"""
Rfishing.py — tiny Redfish helper (python-redfish-library)
pip install redfish
"""

import argparse, json, sys
from typing import Any, Dict, Optional
from redfish import redfish_client
from redfish.rest.v1 import ServerDownOrUnreachableError

# ---- Defaults (override via CLI) ----
DEFAULT_HOST = "https://hydra-ipmi.svyourmom.org"
DEFAULT_USER = "admin"
DEFAULT_PASSWORD = "password"

def jprint(x: Any): print(json.dumps(x, indent=2, sort_keys=True))

def rf_login(base_url: str, username: str, password: str, insecure: bool):
    cafile = None if insecure else True
    try:
        cli = redfish_client(
            base_url=base_url,
            username=username,
            password=password,
            default_prefix="/redfish/v1",
            cafile=cafile,
        )
        cli.login(auth="session")
        return cli
    except ServerDownOrUnreachableError as e:
        print(f"ERROR: connect/login failed: {e}", file=sys.stderr)
        sys.exit(1)

def rf_get(cli, path: str) -> Dict[str, Any]:
    r = cli.get(path)
    if r.status not in (200, 201):
        raise RuntimeError(f"GET {path} -> {r.status}: {r.text}")
    return r.dict

def rf_post(cli, path: str, body: Dict[str, Any]):
    r = cli.post(path, body=body)
    if r.status not in (200, 201, 202, 204):
        raise RuntimeError(f"POST {path} -> {r.status}: {r.text}")
    return r

def get_action_target(obj: Dict[str, Any], name: str) -> Optional[str]:
    acts = obj.get("Actions") or {}
    if name in acts and isinstance(acts[name], dict):
        return acts[name].get("target")
    oem = acts.get("Oem") or {}
    if name in oem and isinstance(oem[name], dict):
        return oem[name].get("target")
    return None

# ----- Commands -----
def cmd_inspect(cli) -> None:
    info: Dict[str, Any] = {}

    mgr = rf_get(cli, "/Managers/Self")
    info["Manager"] = {
        "FirmwareVersion": mgr.get("FirmwareVersion"),
        "PowerState": mgr.get("PowerState"),
        "Status": mgr.get("Status"),
    }
    info["ManagerResetTarget"] = get_action_target(mgr, "#Manager.Reset")

    sysobj = rf_get(cli, "/Systems/Self")
    info["System"] = {
        "PowerState": sysobj.get("PowerState"),
        "Status": sysobj.get("Status"),
        "Boot": sysobj.get("Boot"),
    }
    info["SystemResetTarget"] = get_action_target(sysobj, "#ComputerSystem.Reset")

    # VirtualMedia summary
    vm_col_uri = (mgr.get("VirtualMedia") or {}).get("@odata.id")
    if vm_col_uri:
        vm_col = rf_get(cli, vm_col_uri)
        info["VirtualMediaURIs"] = [m.get("@odata.id") for m in vm_col.get("Members", [])]

    jprint(info)

def cmd_reboot_host(cli, reset_type: str) -> None:
    """Reboot the HOST (ComputerSystem.Reset)."""
    sysobj = rf_get(cli, "/Systems/Self")
    target = get_action_target(sysobj, "#ComputerSystem.Reset") or "/Systems/Self/Actions/ComputerSystem.Reset"
    rf_post(cli, target, {"ResetType": reset_type})
    print(f"Host reset requested ({reset_type}).")

def cmd_bmc_reset(cli, reset_type: str) -> None:
    """Reboot the BMC (Manager.Reset)."""
    mgr = rf_get(cli, "/Managers/Self")
    target = get_action_target(mgr, "#Manager.Reset") or "/Managers/Self/Actions/Manager.Reset"
    rf_post(cli, target, {"ResetType": reset_type})
    print(f"BMC reset requested ({reset_type}).")

# ----- Main -----
def main():
    ap = argparse.ArgumentParser(description="Rfishing — small Redfish helper (python-redfish-library)")
    ap.add_argument("--host", default=DEFAULT_HOST, help="BMC base URL, e.g. https://bmc-host")
    ap.add_argument("--user", default=DEFAULT_USER, help="BMC username")
    ap.add_argument("--password", default=DEFAULT_PASSWORD, help="BMC password")
    ap.add_argument("--insecure", action="store_true", help="Skip TLS verification")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_inspect = sub.add_parser("inspect", help="Summarize Manager/System/VirtualMedia")

    p_reboot = sub.add_parser("reboot", help="Reboot the HOST (ComputerSystem.Reset)")
    p_reboot.add_argument("--type", default="ForceRestart",
                          choices=["On","ForceOff","ForceRestart","GracefulRestart","GracefulShutdown","PowerCycle"],
                          help="ResetType for ComputerSystem.Reset (default: ForceRestart)")

    p_bmc = sub.add_parser("bmc-reset", help="Reboot the BMC (Manager.Reset)")
    p_bmc.add_argument("--type", default="ForceRestart",
                       choices=["GracefulRestart","ForceRestart"],
                       help="ResetType for Manager.Reset (default: ForceRestart)")

    args = ap.parse_args()
    cli = rf_login(args.host, args.user, args.password, args.insecure)
    try:
        if args.cmd == "inspect":
            cmd_inspect(cli)
        elif args.cmd == "reboot":
            cmd_reboot_host(cli, args.type)
        elif args.cmd == "bmc-reset":
            cmd_bmc_reset(cli, args.type)
    finally:
        try: cli.logout()
        except Exception: pass

if __name__ == "__main__":
    main()

