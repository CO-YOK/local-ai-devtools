import sys,os
os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1")
def offline(event,args):
    if event in ("socket.connect","socket.getaddrinfo","socket.sendto","socket.bind"):
        raise PermissionError("离线模式禁止网络连接")
sys.addaudithook(offline)
if sys.stdout is None: sys.stdout=open(os.devnull,"w")
if sys.stderr is None: sys.stderr=open(os.devnull,"w")
import server
def load():
    server.load_model()
    if server.AI["state"]!="ready": raise RuntimeError(server.AI["error"])
def generate(mode,prompt,emit):
    return server.do_generate_stream(mode,prompt,emit,auto_retry=False)


def cancel():
    server.provider.cancel()


def model_name():
    return server.AI["model"]
