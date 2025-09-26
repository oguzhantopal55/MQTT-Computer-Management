import paho.mqtt.client as mqtt
import tkinter as tk
from tkinter import simpledialog, scrolledtext
import json
#Change with your own broker IP and port.
BROKER ="0.0.0.0"
PORT = 0
TOPIC_REQUEST = "system/request"
TOPIC_RESPONSE = "system/response"
TOPIC_COMMAND = "system/command"
TOPIC_CLIENTS = "system/clients"
TOPIC_REQUEST_APPS = "system/request/apps"
TOPIC_RESPONSE_APPS = "system/response/apps"

default_logs = []
default_ids_by_level = {"High": [], "Medium": [], "Low": []}

clients = {}

def get_target_info(prompt_text="Enter target hostname or IP:"):
    """Helper function to get target hostname or IP and create appropriate payload"""
    target = simpledialog.askstring("Input", prompt_text, parent=root)
    if not target:
        return None, None
    
    # Try to determine if it's an IP address or hostname
    import re
    ip_pattern = r'^(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$'
    
    if re.match(ip_pattern, target):
        # It's an IP address
        return {"target_ip": target}, target
    else:
        # It's a hostname
        return {"target_hostname": target}, target

def request_apps():
    payload, target = get_target_info("Enter target hostname or IP:")
    if payload:
        client.publish(TOPIC_REQUEST_APPS, json.dumps(payload))

def load_defaults():
    global default_logs, default_ids_by_level
    try:
        with open("default_logs.txt", "r") as f:
            default_logs = [line.strip() for line in f if line.strip()]
    except:
        default_logs = ["System"]

    current_level = None
    try:
        with open("default_ids.txt", "r") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                if line.startswith("#"):
                    if "High" in line: current_level = "High"
                    elif "Medium" in line: current_level = "Medium"
                    elif "Low" in line: current_level = "Low"
                else:
                    if current_level:
                        default_ids_by_level[current_level].append(int(line))
    except:
        pass

load_defaults()

def on_message(client, userdata, msg):
    payload = json.loads(msg.payload.decode())
    
    if msg.topic == TOPIC_RESPONSE:
        text_area.insert(tk.END, f"[Response] {json.dumps(payload, indent=2)}\n\n")

    elif msg.topic.startswith(TOPIC_CLIENTS):
        hostname = payload.get("hostname")
        ips = payload.get("ips", [])
        mac = payload.get("mac") 

        if hostname not in clients:
            clients[hostname] = {"ips": set(), "mac": None}

        clients[hostname]["ips"].update(ips)
        clients[hostname]["mac"] = mac

        ip_str = ', '.join(ips)
        mac_str = mac if mac else ""
        text_area.insert(tk.END, f"[Client Connected] {hostname}\n  IPs: {ip_str}\n  MAC: {mac_str}\n")

    elif msg.topic == TOPIC_RESPONSE_APPS:
        text_area.insert(tk.END, f"[Installed Apps]\n{json.dumps(payload, indent=2)}\n\n")


def request_logs():
    payload, target = get_target_info("Enter target hostname or IP:")
    if not payload:
        return
        
    logs = simpledialog.askstring("Input", "Enter log names (comma separated):", parent=root)
    ids = simpledialog.askstring("Input", "Enter event IDs (comma separated, optional):", parent=root)
    last_n = simpledialog.askinteger("Input", "Enter number of last events (default 50):", parent=root, minvalue=1, maxvalue=1000)
    level = simpledialog.askstring("Input", "Enter log level(Critical, Warning, Information):", parent=root)
    
    payload.update({
        "logs": [l.strip() for l in logs.split(",")] if logs else ["System"],
        "ids": [int(i.strip()) for i in ids.split(",")] if ids else [],
        "lastN": last_n if last_n else 50,
        "level": level if level else "All"
    })
    client.publish(TOPIC_REQUEST, json.dumps(payload))

def request_default_logs():
    payload, target = get_target_info("Enter target hostname or IP (leave empty for all):")
    if payload is None:
        payload = {}
        target = "ALL"
        
    mon_level = simpledialog.askstring("Monitoring Level", "Choose level: High / Medium / Low / All", parent=root)
    if not mon_level:
        return
        
    level_cap = mon_level.capitalize()
    if level_cap == "High":
        ids = default_ids_by_level["High"]
        level_name = "Critical"
    elif level_cap == "Medium":
        ids = default_ids_by_level["Medium"]
        level_name = "Warning"
    elif level_cap == "Low":
        ids = default_ids_by_level["Low"]
        level_name = "Information"
    elif level_cap == "All":
        ids = sum(default_ids_by_level.values(), [])
        level_name = "All"
    else:
        text_area.insert(tk.END, f"[Error] Invalid level '{mon_level}'\n")
        return

    payload.update({
        "logs": default_logs,
        "ids": ids,
        "lastN": 50,
        "level": level_name
    })
    client.publish(TOPIC_REQUEST, json.dumps(payload))
    text_area.insert(tk.END, f"[Request Sent] Default logs ({mon_level}) to {target}\n")

def send_command():
    payload, target = get_target_info("Enter target hostname or IP:")
    if not payload:
        return
        
    command = simpledialog.askstring("Command", "Enter command to execute:", parent=root)
    if command:
        payload["command"] = command
        client.publish(TOPIC_COMMAND, json.dumps(payload))

def show_clients():
    if clients:
        text_area.insert(tk.END, "=== Connected Clients ===\n")
        for hostname, info in clients.items():
            ip_list = ", ".join(info["ips"])
            mac_addr = info.get("mac", "N/A")  # single string now
            text_area.insert(tk.END, f"Hostname: {hostname}\n")
            text_area.insert(tk.END, f"  IPs: {ip_list}\n")
            text_area.insert(tk.END, f"  MAC: {mac_addr}\n\n")
    else:
        text_area.insert(tk.END, "No clients connected.\n")


def set_IP():
    payload, target = get_target_info("Enter target hostname or IP:")
    if not payload:
        return
        
    ethernet = simpledialog.askstring("Adapter", "Enter Adapter to change:", parent=root)
    ip = simpledialog.askstring("IP", "Enter desired IP:", parent=root)
    
    if ethernet and ip:
        command = f'netsh interface ip set address name="{ethernet}" static {ip} 255.255.255.0'
        payload["command"] = command
        client.publish(TOPIC_COMMAND, json.dumps(payload))

def system_info():
    payload, target = get_target_info("Enter target hostname or IP:")
    if not payload:
        return
        
    payload["command"] = "systeminfo"
    client.publish(TOPIC_COMMAND, json.dumps(payload))

def change_password():
    payload, target = get_target_info("Enter target hostname or IP (leave empty for all):")
    
    username = simpledialog.askstring("Username", "Enter username:", parent=root)
    if not username:
        text_area.insert(tk.END, "[Error] Username is required.\n")
        return

    new_password = simpledialog.askstring("Password", "Enter new password (leave empty for blank password):", parent=root, show='*')
    if new_password is None:
        new_password = ""
    
    payload = payload or {}  # if target is None, payload is empty → send to all clients
    payload["command"] = f'net user "{username}" "{new_password}"'
    
    client.publish(TOPIC_COMMAND, json.dumps(payload))
    
    target_text = target if target else "ALL clients"
    text_area.insert(tk.END, f"[Command Sent] Password change request sent to {target_text}\n")

def start_windows_update():
    payload, target = get_target_info("Enter target hostname or IP (leave empty for all):")
    if payload is None:
        payload = {}
        target = "ALL"

    # Commands to start Windows Update service and trigger update
    commands = [
        'net start wuauserv',
        'powershell -Command "Start-Process usoclient -ArgumentList StartScan -Wait"',
        'powershell -Command "Start-Process usoclient -ArgumentList StartDownload -Wait"',
        'powershell -Command "Start-Process usoclient -ArgumentList StartInstall -Wait"'
    ]

    # Send commands as a JSON array so client executes them sequentially
    payload["commands"] = commands
    client.publish(TOPIC_COMMAND, json.dumps(payload))
    text_area.insert(tk.END, f"[Command Sent] Windows Update triggered for {target}\n")


# UI Setup
root = tk.Tk()
root.title("Admin Client")
root.geometry("1200x700")

main_frame = tk.Frame(root)
main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

left_frame = tk.Frame(main_frame, width=250)
left_frame.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
left_frame.pack_propagate(False)

tk.Label(left_frame, text="Log & System Functions", font=("Arial", 10, "bold")).pack(pady=(0,5))

btn_clients = tk.Button(left_frame, text="Show Clients", command=show_clients, bg="lightyellow")
btn_clients.pack(pady=5, fill="x")

btn_cmd = tk.Button(left_frame, text="Send Command", command=send_command, bg="salmon")
btn_cmd.pack(pady=5, fill="x")

btn_update = tk.Button(left_frame, text="Start Windows Update", command=start_windows_update, bg="lavender")
btn_update.pack(pady=5, fill="x")

btn_ip = tk.Button(left_frame, text="Set IP for client", command=set_IP, bg="lavender")
btn_ip.pack(pady=5, fill="x")

btn_password = tk.Button(left_frame, text="Change User Password", command=change_password, bg="lavender")
btn_password.pack(pady=5, fill="x")

btn_apps = tk.Button(left_frame, text="Request Installed Apps", command=request_apps, bg="lightgreen")
btn_apps.pack(pady=5, fill="x")

btn_info = tk.Button(left_frame, text="Get System Information", command=system_info, bg="lightgreen")
btn_info.pack(pady=5, fill="x")

btn_logs = tk.Button(left_frame, text="Request Logs", command=request_logs, bg="lightblue")
btn_logs.pack(pady=5, fill="x")

btn_default = tk.Button(left_frame, text="Request Default Logs", command=request_default_logs, bg="lightblue")
btn_default.pack(pady=5, fill="x")

tk.Frame(left_frame, height=2, bg="gray").pack(fill="x", pady=10)

text_area = scrolledtext.ScrolledText(main_frame, wrap=tk.WORD, width=80, height=35)
text_area.pack(side=tk.RIGHT, fill="both", expand=True)

client = mqtt.Client()
client.on_message = on_message
client.connect(BROKER, PORT, 60)
client.subscribe(TOPIC_RESPONSE)
client.subscribe(f"{TOPIC_CLIENTS}/#")
client.subscribe(TOPIC_RESPONSE_APPS)
import threading
threading.Thread(target=client.loop_forever, daemon=True).start()

root.mainloop()