"""UTF-8 worker pipes and complete-line decoding for Windows GUI executables."""
import io,os,sys,json


def configure_worker_streams():
    def stream(name,identifier):
        current=getattr(sys,name,None)
        if current is not None:
            if hasattr(current,'reconfigure'):current.reconfigure(encoding='utf-8',errors='backslashreplace',line_buffering=True,write_through=True)
            return current
        if os.name=='nt':
            import ctypes,msvcrt
            from ctypes import wintypes
            kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            kernel.GetStdHandle.argtypes=[wintypes.DWORD];kernel.GetStdHandle.restype=wintypes.HANDLE
            kernel.GetCurrentProcess.restype=wintypes.HANDLE
            kernel.DuplicateHandle.argtypes=[wintypes.HANDLE,wintypes.HANDLE,wintypes.HANDLE,ctypes.POINTER(wintypes.HANDLE),wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
            kernel.DuplicateHandle.restype=wintypes.BOOL
            handle=kernel.GetStdHandle(identifier);process=kernel.GetCurrentProcess();duplicate=wintypes.HANDLE()
            if handle and handle!=ctypes.c_void_p(-1).value and kernel.DuplicateHandle(process,handle,process,ctypes.byref(duplicate),0,False,2):
                fd=msvcrt.open_osfhandle(duplicate.value,os.O_WRONLY|os.O_BINARY)
                return io.TextIOWrapper(io.FileIO(fd,'w'),encoding='utf-8',errors='backslashreplace',line_buffering=True,write_through=True)
        return open(os.devnull,'w',encoding='utf-8')
    sys.stdout=stream('stdout',-11);sys.stderr=stream('stderr',-12)
    sys.__stdout__=sys.stdout;sys.__stderr__=sys.stderr


class WorkerLogBuffer:
    def __init__(self):self.pending=bytearray()
    def feed(self,data,final=False):
        self.pending.extend(data);parts=bytes(self.pending).split(b'\n')
        self.pending=bytearray(parts.pop())
        if final and self.pending:parts.append(bytes(self.pending));self.pending.clear()
        lines=[]
        for raw in parts:
            raw=raw.rstrip(b'\r')
            if not raw:continue
            try:line=raw.decode('utf-8')
            except UnicodeDecodeError:
                try:line=raw.decode('gb18030')
                except UnicodeDecodeError:line=raw.decode('utf-8',errors='replace')
            try:
                entry=json.loads(line)
                line=entry.get('message','计算产物已保存' if entry.get('state')=='succeeded' else line) if isinstance(entry,dict) else line
            except ValueError:pass
            lines.append(str(line))
        return lines
