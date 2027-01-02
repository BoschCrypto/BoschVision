"""Builds the Windows trial folder. The phone topics act as passwords, so the zip must never be committed.
    python3 scripts/apex/make_trial_zip.py OUT.zip [PHONE_CONFIG]"""
import glob, os, sys, zipfile
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BAT = r"""@echo off
title {title}
cd /d "%~dp0"
if not exist "app\hf_trading_bot" (
  echo Please extract the whole zip first: right-click it and choose "Extract All".
  pause & exit /b
)
set "PYTHONPATH=%~dp0app"
set "APEX_HOME=%~dp0."
set "PY=python"
python -c "import sys; sys.exit(sys.version_info<(3,10))" >nul 2>&1
if errorlevel 1 set "PY=py -3"
%PY% -c "import sys; sys.exit(sys.version_info<(3,10))" >nul 2>&1
if errorlevel 1 (
  echo Python 3.10 or newer was not found. Install it from python.org, then try again.
  pause & exit /b
)
{body}
pause
"""
RUN = r""":again
%PY% -m hf_trading_bot.apex_exec.trial {cmd}
if errorlevel 1 (
  echo Something went wrong. Trying again in 30 seconds...
  timeout /t 30 >nul
  goto again
)"""
ONCE = r"%PY% -m hf_trading_bot.apex_exec.trial {cmd}"
README = """APEX NO-MONEY TRIAL

Pretend money only. This program has no Coinbase login and cannot place a real order.

1. PRACTICE         Opens two pretend trades straight away, so you can try the alerts and the kill button.
2. START TRIAL      The real trial. Leave the window open and the computer on. It often waits days for a trade.
3. REPORT           Shows how it is going.
4. TURN BACK ON     Turns the trial back on after you pressed the kill button.

Do the practice first, and not while the trial is running: both listen to the same kill button.
To stop: click the window and press Ctrl+C. If it asks "Terminate batch job", type Y and press Enter.
Keep this folder private: apex_phone.json holds the secret names of your phone alerts.
"""
def main(out, cfg):
    d = "ApexTrial/"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in [f"{ROOT}/hf_trading_bot/__init__.py", *sorted(glob.glob(f"{ROOT}/hf_trading_bot/apex_exec/*.py"))]:
            if f.endswith(("coinbase_orders.py", "live.py")): continue           # the trial must not even contain code that can send real orders
            z.write(f, d + "app/" + os.path.relpath(f, ROOT))
        for name, title, body in [("1 PRACTICE", "Apex PRACTICE", ONCE.format(cmd="practice")), ("2 START TRIAL", "Apex TRIAL - leave open", RUN.format(cmd="run")),
                                  ("3 REPORT", "Apex report", ONCE.format(cmd="report")), ("4 TURN BACK ON", "Apex turn back on", ONCE.format(cmd="resume"))]:
            z.writestr(d + name + ".bat", BAT.format(title=title, body=body).replace("\n", "\r\n"))
        z.writestr(d + "READ ME.txt", README.replace("\n", "\r\n")); z.write(cfg, d + "apex_phone.json")
    print(out, os.path.getsize(out), "bytes")
if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else os.path.expanduser("~/.apex_phone.json"))
