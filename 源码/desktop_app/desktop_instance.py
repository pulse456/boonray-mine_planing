"""A single desktop window, with queued launch requests over local Qt IPC."""
import hashlib,json
from PySide6.QtCore import QObject,Signal,QIODevice
from PySide6.QtNetwork import QLocalServer,QLocalSocket
from locations import APP_VERSION, SOFTWARE_HOME


class DesktopInstance(QObject):
    requested=Signal(list)

    def __init__(self,parent=None):
        super().__init__(parent)
        identity=(str(SOFTWARE_HOME.resolve()).casefold()+'/v'+APP_VERSION).encode('utf8')
        self.name='MineOperationsDesktop-'+hashlib.sha256(identity).hexdigest()[:20]
        self.server=QLocalServer(self);self.server.newConnection.connect(self._accept)
        self.sockets={};self.activation_count=0

    def notify_existing(self,args):
        socket=QLocalSocket()
        socket.connectToServer(self.name,QIODevice.OpenModeFlag.ReadWrite)
        if not socket.waitForConnected(700):return False
        payload=json.dumps({'schema':'desktop-activate.v1','args':list(args)},ensure_ascii=False).encode('utf8')+b'\n'
        socket.write(payload);socket.flush()
        # Keep the Windows pipe open until the receiver consumes the message.
        # Closing immediately can discard data before a busy 3D window accepts it.
        socket.waitForBytesWritten(1500)
        socket.waitForReadyRead(60000)
        socket.disconnectFromServer()
        return True

    def listen(self):
        return self.server.listen(self.name)

    def _accept(self):
        while self.server.hasPendingConnections():
            socket=self.server.nextPendingConnection();self.sockets[socket]=bytearray()
            socket.readyRead.connect(lambda s=socket:self._read(s))
            socket.disconnected.connect(lambda s=socket:self._closed(s))
            self._read(socket)

    def _read(self,socket):
        data=self.sockets.get(socket)
        if data is None:return
        data.extend(bytes(socket.readAll()))
        if len(data)>65536:socket.abort();return
        if b'\n' not in data:return
        try:
            message=json.loads(bytes(data).split(b'\n',1)[0])
            if message.get('schema')!='desktop-activate.v1':return
            args=message['args']
            if not isinstance(args,list) or not all(isinstance(a,str) for a in args):return
            self.activation_count+=1
            socket.write(b'OK\n');socket.flush();socket.waitForBytesWritten(500)
            self.requested.emit(args)
        except (ValueError,KeyError,TypeError):pass
        finally:socket.disconnectFromServer()

    def _closed(self,socket):
        if socket in self.sockets and socket.bytesAvailable():self._read(socket)
        self._drop(socket)

    def _drop(self,socket):
        if socket in self.sockets:
            self.sockets.pop(socket,None);socket.deleteLater()

    def close(self):
        self.server.close()
