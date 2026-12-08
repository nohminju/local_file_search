"""Windows가 보고하는 전원·CPU 상태. 전원 계획이나 다른 프로세스는 변경하지 않음."""
import ctypes as ct
from ctypes import wintypes as wt
import os
import re
import subprocess
import time

k32 = ct.WinDLL('kernel32', use_last_error=True)
k32.GetCurrentProcess.restype = wt.HANDLE
process = k32.GetCurrentProcess()
k32.GetPriorityClass.argtypes = [wt.HANDLE]
k32.GetPriorityClass.restype = wt.DWORD
k32.SetPriorityClass.argtypes = [wt.HANDLE, wt.DWORD]
k32.GetProcessAffinityMask.argtypes = [wt.HANDLE, ct.POINTER(ct.c_size_t), ct.POINTER(ct.c_size_t)]

class FileTime(ct.Structure):
    _fields_ = [('low', wt.DWORD), ('high', wt.DWORD)]
    def seconds(self):
        return ((self.high << 32) | self.low) / 10_000_000

class PowerStatus(ct.Structure):
    _fields_ = [('ac', wt.BYTE), ('flags', wt.BYTE), ('percent', wt.BYTE), ('reserved', wt.BYTE),
                ('seconds', wt.DWORD), ('full_seconds', wt.DWORD)]

class ProcessorPower(ct.Structure):
    _fields_ = [(name, wt.ULONG) for name in ('number','max_mhz','current_mhz','limit_mhz','max_idle','current_idle')]

def fixed_process_state():
    if k32.GetPriorityClass(process) != 0x20:
        if not k32.SetPriorityClass(process, 0x20):
            raise ct.WinError(ct.get_last_error())
    own, system = ct.c_size_t(), ct.c_size_t()
    if not k32.GetProcessAffinityMask(process, ct.byref(own), ct.byref(system)):
        raise ct.WinError(ct.get_last_error())
    return dict(affinity=own.value, system_affinity=system.value,
                priority=k32.GetPriorityClass(process), logical_processors=os.cpu_count())

def scheme():
    text = subprocess.check_output(['powercfg','/getactivescheme']).decode('utf-8',errors='replace')
    return re.search(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',text).group(0).lower()

def sample():
    idle, kernel, user = FileTime(), FileTime(), FileTime()
    if not k32.GetSystemTimes(ct.byref(idle),ct.byref(kernel),ct.byref(user)):
        raise ct.WinError(ct.get_last_error())
    power = PowerStatus()
    ok = k32.GetSystemPowerStatus(ct.byref(power))
    reported = None
    try:
        array = (ProcessorPower * os.cpu_count())()
        status = ct.WinDLL('powrprof').CallNtPowerInformation(11,None,0,ct.byref(array),ct.sizeof(array))
        if status == 0:
            reported = [dict(current_mhz=p.current_mhz,max_mhz=p.max_mhz,limit_mhz=p.limit_mhz) for p in array]
    except (AttributeError,OSError):
        pass
    return dict(wall=time.perf_counter(), own_cpu=time.process_time(), idle=idle.seconds(),
                system_total=kernel.seconds()+user.seconds(), ac=power.ac if ok else None,
                battery_percent=power.percent if ok else None, reported_processor_power=reported)

def utilization(start,end):
    total = end['system_total']-start['system_total']
    idle = end['idle']-start['idle']
    own = end['own_cpu']-start['own_cpu']
    if total <= 0:
        return None
    busy = 100*(total-idle)/total
    return dict(system_busy_percent=busy, own_percent=100*own/total,
                other_busy_percent_estimate=max(0.,busy-100*own/total), own_cpu_seconds=own)
