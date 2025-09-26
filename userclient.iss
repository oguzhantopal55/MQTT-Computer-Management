[Setup]
AppName=User Client
AppVersion=1.0
DefaultDirName={pf}\UserClient
DisableProgramGroupPage=yes
OutputDir=.
PrivilegesRequired=admin
Compression=lzma

[Files]
; Bundle both Python installers
Source: "python-3.13.7-amd64.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall
Source: "python-3.13.7.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall

; Your Python script
Source: "User_Client.py"; DestDir: "{app}"; Flags: ignoreversion

[Run]
; Stop and remove existing service (safe if it doesn't exist)
Filename: "cmd"; Parameters: "/C py -3 ""{app}\User_Client.py"" stop"; \
  WorkingDir: "{app}"; Flags: runhidden waituntilterminated; StatusMsg: "Stopping existing service..."
Filename: "cmd"; Parameters: "/C py -3 ""{app}\User_Client.py"" remove"; \
  WorkingDir: "{app}"; Flags: runhidden waituntilterminated; StatusMsg: "Removing existing service..."

; Install Python if missing
Filename: "{tmp}\python-3.13.7-amd64.exe"; Parameters: "/quiet InstallAllUsers=1 PrependPath=1 Include_pip=1"; \
  Check: Is64BitInstallMode; Flags: runhidden waituntilterminated; StatusMsg: "Installing Python x64..."
Filename: "{tmp}\python-3.13.7.exe"; Parameters: "/quiet InstallAllUsers=1 PrependPath=1 Include_pip=1"; \
  Check: not Is64BitInstallMode; Flags: runhidden waituntilterminated; StatusMsg: "Installing Python x86..."

; Upgrade pip
Filename: "cmd"; Parameters: "/C py -3 -m pip install --upgrade pip"; \
  Flags: runhidden waituntilterminated; StatusMsg: "Upgrading pip..."

; Install dependencies
Filename: "cmd"; Parameters: "/C py -3 -m pip install paho-mqtt pywin32 psutil"; \
  Flags: runhidden waituntilterminated; StatusMsg: "Installing Python packages..."

; Register the service (will run as LocalSystem because installer is elevated)
Filename: "cmd"; Parameters: "/C py -3 ""{app}\User_Client.py"" install"; \
  WorkingDir: "{app}"; Flags: runhidden waituntilterminated; StatusMsg: "Registering service..."

; Configure service to auto-start
Filename: "sc"; Parameters: "config UserClientService start= delayed-auto obj= LocalSystem"; \
  Flags: runhidden waituntilterminated; StatusMsg: "Setting service to auto-start with LocalSystem..."

; Start the service
Filename: "sc"; Parameters: "start UserClientService"; \
  Flags: runhidden waituntilterminated; StatusMsg: "Starting service..."

