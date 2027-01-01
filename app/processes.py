"""Supervise the workbench's Python pipeline and all its child processes."""
import os
import signal
import subprocess
import sys
import threading
import uuid
import time
from .guard import redact


class Cancelled(Exception):
    pass


def checkpoint(stop):
    if stop is not None and stop.is_set():
        raise Cancelled()


def managed_run(cmd, *, cwd, stdout, stderr, timeout, env, stop=None):
    checkpoint(stop)
    # Wait for the parent to install the OS job before importing the pipeline.
    if cmd[1:4] != ["-X","utf8","-m"] or cmd[4] not in ("app.cli","app.director"):
        raise ValueError("Unexpected pipeline command")
    gate = ("import sys,runpy; target=sys.argv.pop(1); "
            "sys.stdin.buffer.read(1)==b'1' or sys.exit(1); "
            "runpy.run_module(target,run_name='__main__',alter_sys=True)")
    args=[cmd[0],"-X","utf8","-c",gate,*cmd[4:]]
    windows=os.name=="nt"
    group=None
    reader=None
    process=subprocess.Popen(args,cwd=cwd,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                             stderr=stderr,start_new_session=not windows,
                             creationflags=subprocess.CREATE_NO_WINDOW if windows else 0)
    try:
        if windows:
            import win32api, win32job, win32con
            group=win32job.CreateJobObject(None,"EduVideo-"+uuid.uuid4().hex)
            kind=win32job.JobObjectExtendedLimitInformation
            limits=win32job.QueryInformationJobObject(group,kind)
            limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(group,kind,limits)
            child=win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE,False,process.pid)
            try:
                win32job.AssignProcessToJobObject(group,child)
            finally:
                child.Close()
        def drain():
            for line in process.stdout:
                stdout.write((redact(line.decode("utf8","replace").rstrip())+"\n").encode("utf8"))
                stdout.flush()
        reader=threading.Thread(target=drain, daemon=True)
        reader.start()
        process.stdin.write(b"1")
        process.stdin.close()
        deadline=time.monotonic()+timeout
        while process.poll() is None:
            checkpoint(stop)
            if time.monotonic()>=deadline:
                raise subprocess.TimeoutExpired(cmd,timeout)
            time.sleep(.1)
        checkpoint(stop)
        return subprocess.CompletedProcess(cmd,process.returncode)
    finally:
        if group is not None:
            group.Close()
        if not windows:
            try:
                os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)
        if reader:
            reader.join(timeout=5)
        process.stdin.close()
        process.stdout.close()
