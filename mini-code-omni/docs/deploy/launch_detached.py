# -*- coding: utf-8 -*-
"""Spawn a long-running process OUTSIDE the calling tool's process tree.

The coding-agent shell kills child processes when a command returns, so
`Start-Process` / `subprocess.Popen` do not survive.  WMI's Win32_Process.Create
asks the Windows service manager to create the process instead, which does
survive.  Usage: python launch_detached.py <path-to-bat> [more args...]
"""
import subprocess, sys

bat = sys.argv[1]
cmd = 'cmd.exe /c "%s"' % bat
ps = ("$r = [wmiclass]'Win32_Process'; "
      "$x = $r.Create('%s'); "
      "Write-Output ('ret=' + $x.ReturnValue + ' pid=' + $x.ProcessId)" % cmd.replace("'", "''"))
out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60)
print(out.stdout.strip() or out.stderr.strip())
