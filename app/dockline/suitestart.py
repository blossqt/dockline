r"""suitestart: a suite app starting the moment its person signs in to Windows.

SHARED FILE - the same file sits in the suite's apps that start with Windows
(Keytap, Dropshift, Dockline). This copy, in Hanami, is the original: change it
here and copy it over; Hanami's tests/check_copies.py says whether they match.

Why not the Run key: Windows starts what the Run key lists about 30 s after the
taskbar, one program at a time, waiting up to 30 s for each to settle before
the next. On the user's PC (2026-12-13) that put Hanami 2 min 25 s after the
taskbar, behind Windows Security, Realtek, Steam, NVIDIA Broadcast and the
other suite apps - which themselves start in a second or two.

A Task Scheduler task with a sign-in trigger is started by Windows at once and
in parallel, without that queue. It is made for this user alone, unelevated, at
normal priority (a task's own default is below normal, with low disk priority),
with no time limit and no battery rule.

    is_on(app)                 whether it starts with Windows (a task, or an old Run entry)
    turn_on(app, args)         start it with Windows: a task, or the Run key if no task can be made
    turn_off(app)              neither
    refresh(app, args)         at each start: an old Run entry of this copy (or of a copy that is
                               gone) becomes a task; a task of a copy that is gone points here

Slow calls (schtasks takes ~0.1-0.3 s): call refresh on a thread of its own.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import winreg
from pathlib import Path

RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'     # a test points it elsewhere
TASK_PREFIX = ''                                                # and puts its own name in front of tasks
_NO_WINDOW = 0x08000000                                         # CREATE_NO_WINDOW: no console flashes up


def escape(text: str) -> str:
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def task_name(app: str) -> str:
    return f'{TASK_PREFIX}{app} at sign-in'


def command(args: tuple[str, ...] = ()) -> tuple[str, list[str], str]:
    """How this copy is started: its program, arguments and folder."""
    if getattr(sys, 'frozen', False):
        program = Path(sys.executable)
        return str(program), list(args), str(program.parent)
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    main = Path(__file__).resolve().parents[1] / 'main.py'
    return str(pythonw), [str(main), *args], str(main.parent)


def command_line(args: tuple[str, ...] = ()) -> str:
    program, arguments, _ = command(args)
    return subprocess.list2cmdline([program, *arguments])


# --------------------------------------------------------------------------- the old Run entry

def run_entry(app: str) -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return str(winreg.QueryValueEx(key, app)[0])
    except OSError:
        return None


def _set_run_entry(app: str, value: str | None) -> None:
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            if value is not None:
                winreg.SetValueEx(key, app, 0, winreg.REG_SZ, value)
            else:
                try:
                    winreg.DeleteValue(key, app)
                except FileNotFoundError:
                    pass
    except OSError:
        pass


def program_of(line: str) -> str:
    """The program a command line starts: its first word, quoted or not."""
    line = line.strip()
    if line.startswith('"'):
        return line[1:].split('"', 1)[0]
    return line.split(' ', 1)[0]


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _mine_or_gone(program: str) -> bool:
    """A sign-in entry this copy may take over: its own, or one whose program is no longer there.
    One pointing at another copy that still exists is left be."""
    return _same(program, command()[0]) or not Path(program).exists()


# --------------------------------------------------------------------------- the task

def _schtasks(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(['schtasks', *args], capture_output=True, text=True, errors='replace',
                          creationflags=_NO_WINDOW, timeout=20)


def _user() -> str:
    """DOMAIN\\user, as Task Scheduler names whoever signs in."""
    try:
        import ctypes
        size = ctypes.c_ulong(256)
        buffer = ctypes.create_unicode_buffer(size.value)
        if ctypes.windll.secur32.GetUserNameExW(2, buffer, ctypes.byref(size)):     # NameSamCompatible
            return buffer.value
    except (AttributeError, OSError):
        pass
    return f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".lstrip('\\')


def task_xml(app: str, program: str, arguments: list[str], folder: str, user: str) -> str:
    args = subprocess.list2cmdline(arguments)
    return f'''<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>{escape(f'Starts {app} as soon as you sign in to Windows. Made by its "start when I sign in" switch, which also removes it.')}</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{escape(user)}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(user)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>false</AllowHardTerminate>
    <StartWhenAvailable>false</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>4</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(program)}</Command>
      <Arguments>{escape(args)}</Arguments>
      <WorkingDirectory>{escape(folder)}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
'''


def task_program(app: str) -> tuple[str, str] | None:
    """The program and arguments the app's task starts, or None with no task."""
    try:
        done = _schtasks('/Query', '/TN', task_name(app), '/XML')
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    found = re.search(r'<Command>(.*?)</Command>', done.stdout, re.S)
    if not found:
        return None
    given = re.search(r'<Arguments>(.*?)</Arguments>', done.stdout, re.S)
    unescape = lambda s: s.replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"').replace('&apos;', "'").replace('&amp;', '&')  # noqa: E731
    return unescape(found.group(1).strip()).strip('"'), unescape(given.group(1).strip()) if given else ''


def _points_here(have: tuple[str, str] | None, args: tuple[str, ...]) -> bool:
    """Whether a task's program and arguments are this copy's, started with args."""
    program, arguments, _ = command(args)
    return have is not None and _same(have[0], program) and have[1] == subprocess.list2cmdline(arguments)


def _make_task(app: str, args: tuple[str, ...]) -> bool:
    program, arguments, folder = command(args)
    handle, path = tempfile.mkstemp(suffix='.xml', prefix='suitestart-')
    os.close(handle)
    try:
        Path(path).write_text(task_xml(app, program, arguments, folder, _user()), encoding='utf-16')
        done = _schtasks('/Create', '/TN', task_name(app), '/XML', path, '/F')
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    if done.returncode != 0:
        print(f'suitestart: no task for {app}: {(done.stderr or done.stdout).strip()}', file=sys.stderr)
    return done.returncode == 0


def _remove_task(app: str) -> None:
    try:
        _schtasks('/Delete', '/TN', task_name(app), '/F')
    except (OSError, subprocess.SubprocessError):
        pass


# --------------------------------------------------------------------------- the switch

def is_on(app: str) -> bool:
    return run_entry(app) is not None or task_program(app) is not None


def turn_on(app: str, args: tuple[str, ...] = ()) -> bool:
    """Start the app with Windows. A task, and the Run entry gone; the Run entry if no task can be
    made here. Whether it is a task."""
    if not _points_here(task_program(app), args) and not _make_task(app, args):
        _set_run_entry(app, command_line(args))
        return False
    _set_run_entry(app, None)
    return True


def turn_off(app: str) -> None:
    _remove_task(app)
    _set_run_entry(app, None)


def set_on(app: str, on: bool, args: tuple[str, ...] = ()) -> None:
    if on:
        turn_on(app, args)
    else:
        turn_off(app)


def refresh(app: str, args: tuple[str, ...] = ()) -> None:
    """At each start, while the person keeps it on: the old Run entry becomes a task, and a task
    (or entry) left by a copy that is gone, or by this copy with other arguments, points here."""
    if not getattr(sys, 'frozen', False) and 'pythonw' not in Path(sys.executable).name.lower() \
            and os.environ.get('SUITESTART_ANY') != '1':
        return                                  # a console run (python, a test) leaves the sign-in entry be
    entry = run_entry(app)
    if entry is not None:
        if _mine_or_gone(program_of(entry)):
            turn_on(app, args)
        return
    have = task_program(app)
    if have is not None and _mine_or_gone(have[0]) and not _points_here(have, args):
        _make_task(app, args)
