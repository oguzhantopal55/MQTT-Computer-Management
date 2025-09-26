import win32serviceutil
import win32service
import win32event
import paho.mqtt.client as mqtt
import win32evtlog
import socket
import json
import os
import subprocess
import platform
import psutil
#Change with your own broker IP and port.
BROKER = "0.0.0.0"
PORT = 0
TOPIC_REQUEST = "system/request"
TOPIC_RESPONSE = "system/response"
TOPIC_COMMAND = "system/command"
TOPIC_CLIENTS = "system/clients"
TOPIC_REQUEST_APPS = "system/request/apps"
TOPIC_RESPONSE_APPS = "system/response/apps"
TOPIC_CONFIG = "system/config"

LEVEL_MAP = {1: "Critical", 2: "Error", 3: "Warning", 4: "Information", 5: "Verbose"}

def get_lan_ips():
    ips = []
    for iface, addrs in psutil.net_if_addrs().items():
        for addr in addrs:
            if addr.family == socket.AF_INET and (addr.address.startswith("10.") or addr.address.startswith("192.168.") or addr.address.startswith("172.")):
                ips.append(addr.address)
    return list(set(ips))

def get_main_mac():
    for iface, addrs in psutil.net_if_addrs().items():
        has_valid_ip = any(addr.family == socket.AF_INET and not addr.address.startswith(("127.", "169.254.")) for addr in addrs)
        if has_valid_ip:
            for addr in addrs:
                if addr.family == psutil.AF_LINK and addr.address != "00:00:00:00:00:00":
                    return addr.address
    return None

def get_client_info():
    return {"hostname": socket.gethostname(), "ips": get_lan_ips(), "mac": get_main_mac()}

def normalize_command(cmd: str) -> str:
    return cmd.replace("İ", "I") if isinstance(cmd, str) else cmd

def execute_command(cmd: str) -> list:
    try:
        cmd = normalize_command(cmd)
        output = subprocess.check_output(cmd, shell=True, text=True, encoding="utf-8", errors="replace")
        return output.splitlines()
    except subprocess.CalledProcessError as e:
        out = e.output if e.output else str(e)
        return out.splitlines() if out else [str(e)]
    except Exception as e:
        return [str(e)]

def query_events(log_names, ids=None, allowed_levels=None, lastN=50):
    events_list = []
    for log_name in log_names:
        try:
            hlog = win32evtlog.OpenEventLog(None, log_name)
            flags = win32evtlog.EVENTLOG_BACKWARDS_READ | win32evtlog.EVENTLOG_SEQUENTIAL_READ
            total_read = 0
            while total_read < lastN:
                records = win32evtlog.ReadEventLog(hlog, flags, 0)
                if not records:
                    break
                for ev in records:
                    eid = int(ev.EventID & 0xFFFF) if hasattr(ev, "EventID") else ev.EventID
                    if ids and eid not in ids:
                        continue
                    if allowed_levels and ev.EventType not in allowed_levels:
                        continue
                    inserts = ev.StringInserts or []
                    events_list.append({
                        "log": log_name,
                        "event_id": eid,
                        "source": getattr(ev, "SourceName", None),
                        "time": str(getattr(ev, "TimeGenerated", "")),
                        "level": LEVEL_MAP.get(getattr(ev, "EventType", None), str(getattr(ev, "EventType", ""))),
                        "message": inserts
                    })
                    total_read += 1
                    if total_read >= lastN:
                        break
            win32evtlog.CloseEventLog(hlog)
        except Exception as e:
            events_list.append({"log": log_name, "error": str(e)})
    return events_list

def get_installed_apps():
    apps = []
    try:
        if platform.system() == "Windows":
            cmd = [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-ItemProperty HKLM:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\* "
                "| Select-Object DisplayName, DisplayVersion | ConvertTo-Json -Depth 2"
            ]
            result = subprocess.check_output(cmd, text=True, encoding="utf-8", errors="replace")
            try:
                data = json.loads(result)
                if isinstance(data, dict):
                    data = [data]
                for app in data:
                    name = app.get("DisplayName")
                    ver = app.get("DisplayVersion", "")
                    if name:
                        apps.append(f"{name} {ver}".strip())
            except:
                for line in result.splitlines():
                    line = line.strip()
                    if line:
                        apps.append(line)
        elif platform.system() == "Linux":
            result = subprocess.check_output(["dpkg", "-l"], text=True, encoding="utf-8", errors="replace")
            apps = result.splitlines()
        else:
            apps = ["Unsupported platform"]
    except Exception as e:
        apps = [f"Error: {e}"]
    return apps

class UserClientService(win32serviceutil.ServiceFramework):
    _svc_name_ = "UserClientService"
    _svc_display_name_ = "User Client MQTT Service"
    _svc_description_ = "Collects logs and responds to admin via MQTT."

    def __init__(self, args):
        super().__init__(args)
        self.hWaitStop = win32event.CreateEvent(None, 0, 0, None)
        self.client_info = get_client_info()
        self.client = mqtt.Client(client_id=self.client_info["hostname"])
        self.client.on_message = self.on_message
        self.client.on_connect = self.on_connect

        # Last Will
        self.client.will_set(f"{TOPIC_CLIENTS}/{self.client_info['hostname']}", 
                             json.dumps({"status": "disconnected"}), retain=True)

    def on_connect(self, client, userdata, flags, rc):
        client.subscribe(TOPIC_REQUEST)
        client.subscribe(TOPIC_COMMAND)
        client.subscribe(TOPIC_REQUEST_APPS)
        client.publish(f"{TOPIC_CLIENTS}/{self.client_info['hostname']}", json.dumps(self.client_info), retain=True)

    def on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8", errors="replace"))
        except:
            return

        target_hostname = payload.get("target_hostname")
        target_ip = payload.get("target_ip")
        is_target = (not target_hostname and not target_ip) or \
                    (target_hostname and target_hostname == self.client_info["hostname"]) or \
                    (target_ip and target_ip in self.client_info["ips"])
        if not is_target:
            return

        if msg.topic == TOPIC_REQUEST:
            logs = payload.get("logs", ["System"])
            ids = payload.get("ids")
            lastN = payload.get("lastN", 50)
            level = payload.get("level")
            allowed_levels = None
            if level:
                lvl = str(level).lower()
                if lvl == "critical":
                    allowed_levels = [1, 2]
                elif lvl == "warning":
                    allowed_levels = [3]
                elif lvl == "information":
                    allowed_levels = [4]
                elif lvl == "all":
                    allowed_levels = None
            events = query_events(logs, ids=ids, allowed_levels=allowed_levels, lastN=lastN)
            client.publish(TOPIC_RESPONSE, json.dumps({"client_info": self.client_info, "data": events}))

        elif msg.topic == TOPIC_REQUEST_APPS:
            apps = get_installed_apps()
            client.publish(TOPIC_RESPONSE_APPS, json.dumps({"client_info": self.client_info, "apps": apps}))

        elif msg.topic == TOPIC_COMMAND:
            command = payload.get("command")
            if command:
                result_lines = execute_command(command)
                client.publish(TOPIC_RESPONSE, json.dumps({"client_info": self.client_info, "command": command, "result": result_lines}))

    def SvcDoRun(self):
        try:
            self.client.connect(BROKER, PORT, 60)
        except:
            pass
        self.client.loop_start()
        while True:
            rc = win32event.WaitForSingleObject(self.hWaitStop, 60000)
            if rc == win32event.WAIT_OBJECT_0:
                break
            try:
                if not self.client.is_connected():
                    self.client.reconnect()
            except:
                pass

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        try:
            # Clear retained client message by publishing empty payload
            self.client.publish(f"{TOPIC_CLIENTS}/{self.client_info['hostname']}", "", retain=True)
            self.client.loop_stop()
            self.client.disconnect()
        except:
            pass
        win32event.SetEvent(self.hWaitStop)

if __name__ == '__main__':
    win32serviceutil.HandleCommandLine(UserClientService) 