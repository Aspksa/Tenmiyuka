"""Optional, local-only CPU encoder. No file in this module can fetch a model.

Only the separately invoked setup tool creates the activation marker. Source
records are always reselected from SQLite. The LRU holds vectors keyed by
content digest, not raw sentences, IDs, queries or a second copy of the archive.
"""
from collections import OrderedDict
import hashlib
import math
from pathlib import Path
import platform
import sys
import threading

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
ASSETS = {
    "onnx/model_quint8_avx2.onnx": (118453870,"98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f"),
    "tokenizer.json": (9081518,"2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8"),
}
MAX_DOCS = 24
MAX_CHARS = 1400
MIN_SCORE = 0.62  # Conservative candidate cutoff, not a probability.
_CACHE_SIZE = 256
_LABELS = {"absent":"Поиск по словам; локальная модель не установлена",
           "available":"Локальная модель установлена; загрузится при поиске",
           "ready":"Поиск по словам и по смыслу · локально на CPU",
           "unavailable":"Локальная модель недоступна; работает поиск по словам"}
_lock = threading.Lock()
# The portable server uses a single project. Changing projects drops the old
# session & vectors rather than mixing contexts or slowly leaking native memory.
_current = None
_encoder = None
_failed = False
_vectors = OrderedDict()


def home(project_root):
    return Path(project_root) / ".runtime" / "semantic"


def abi():
    return sys.implementation.cache_tag+"-"+sys.platform+"-"+platform.machine().lower()


def _signature(base):
    marker=base / ("enabled-"+abi())
    try:
        # Filesystem metadata only, even when /api/state polls many times.
        stamp=marker.stat().st_mtime_ns
        assets=tuple((s.st_size,s.st_mtime_ns) for s in (
            (base/"assets"/Path(name).name).stat() for name in ASSETS))
        if tuple(n for n,_ in assets)!=tuple(x[0] for x in ASSETS.values()) or not (base/abi()).is_dir():
            return False
        return str(base.absolute()),stamp,assets
    except FileNotFoundError:
        return False if marker.exists() else None
    except OSError:
        return False


def status(project_root):
    sig=_signature(home(project_root))
    state=("absent" if sig is None else "unavailable" if not sig or (sig==_current and _failed)
           else "ready" if sig==_current and _encoder is not None else "available")
    return {"state":state,"label":_LABELS[state],"model":MODEL, "maxCandidates":MAX_DOCS}


def verify_asset(path,expected):
    with path.open("rb") as f:
        return path.stat().st_size==expected[0] and hashlib.file_digest(f,"sha256").hexdigest()==expected[1]


class _Onnx:
    def __init__(self, base):
        for name,expected in ASSETS.items():
            if not verify_asset(base/"assets"/Path(name).name,expected):
                raise ValueError("Model verification failed")
        local_site=str(base/abi())
        if local_site not in sys.path:
            sys.path.insert(0,local_site)  # pinned, explicitly installed wheels; no .pth execution
        import numpy as np
        import tokenizers
        import onnxruntime as ort
        ort.disable_telemetry_events()
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=2
        opts.inter_op_num_threads=1
        self.np=np
        self.tok=tokenizers.Tokenizer.from_file(str(base/"assets"/"tokenizer.json"))
        self.tok.enable_truncation(max_length=128)
        self.tok.enable_padding(pad_id=1,pad_token="<pad>")
        self.session=ort.InferenceSession(str(base/"assets"/"model_quint8_avx2.onnx"),
                                         sess_options=opts,providers=["CPUExecutionProvider"])

    def encode(self,texts):
        np=self.np
        batch=self.tok.encode_batch(texts)
        mask=np.asarray([x.attention_mask for x in batch],dtype=np.int64)
        feed={"input_ids":np.asarray([x.ids for x in batch],dtype=np.int64),
              "attention_mask":mask,"token_type_ids":np.asarray([x.type_ids for x in batch],dtype=np.int64)}
        hidden,=self.session.run(["last_hidden_state"],feed)
        pooled=(hidden*mask[...,None]).sum(axis=1)/np.maximum(mask.sum(axis=1,keepdims=True),1)
        return (pooled/np.maximum(np.linalg.norm(pooled,axis=1,keepdims=True),1e-12)).astype(np.float32)


def rank(project_root, query, candidates):
    """IDs in descending similarity. Inputs must be caller-screened CURRENT sources.
    Batch sizes and cache are hard bounded. Repeated/concurrent failures degrade
    to lexical lookup immediately, never to an online service or another model.
    """
    global _current,_encoder,_failed
    base=home(project_root)
    sig=_signature(base)
    if not sig or not query or not candidates or not _lock.acquire(blocking=False): return []
    try:
        if _current!=sig:
            _current,_encoder,_failed=sig,None,False
            _vectors.clear()
        if _failed: return []
        if _encoder is None: _encoder=_Onnx(base)
        q=_encoder.encode([query[:MAX_CHARS]])[0]
        docs=[]
        for ident,raw in candidates[:MAX_DOCS]:
            excerpt=raw[:MAX_CHARS]
            key=hashlib.sha256(excerpt.encode("utf-8")).digest()
            docs.append((ident,key,excerpt))
        missing={k:t for _,k,t in docs if k not in _vectors}
        items=list(missing.items())
        for i in range(0,len(items),4):
            chunk=items[i:i+4]
            for (k,_),v in zip(chunk,_encoder.encode([t for _,t in chunk]),strict=True):
                _vectors[k]=v
        scores=[]
        for ident,key,_ in docs:
            v=_vectors[key]
            _vectors.move_to_end(key)
            score=float(sum(float(a)*float(b) for a,b in zip(q,v,strict=True)))
            if math.isfinite(score) and score>=MIN_SCORE: scores.append((ident,score))
        while len(_vectors)>_CACHE_SIZE: _vectors.popitem(last=False)
        return [ident for ident,_ in sorted(scores,key=lambda p:-p[1])]
    except Exception:
        # Don't log raw queries, paths, or exception messages from native libs.
        _failed=True
        _encoder=None
        _vectors.clear()
        return []
    finally:
        _lock.release()


def encode_local(project_root,texts):
    """Bounded raw 384-dim features for the explicit disk index or its query.
    Same verified, CPU-only model and lock as the optional ephemeral ranker.
    None means unavailable/busy; never initiate downloads, indexing or retries.
    """
    global _current,_encoder,_failed
    sig=_signature(home(project_root))
    if (not sig or not isinstance(texts,list) or not 1<=len(texts)<=12
            or any(not isinstance(t,str) or not 1<=len(t)<=MAX_CHARS for t in texts)
            or not _lock.acquire(blocking=False)):
        return None
    try:
        if _current!=sig:
            _current,_encoder,_failed=sig,None,False
            _vectors.clear()
        if _failed: return None
        if _encoder is None: _encoder=_Onnx(home(project_root))
        result=[]
        for i in range(0,len(texts),4):
            result.extend(_encoder.encode(texts[i:i+4]))
        return result
    except Exception:
        _failed=True
        _encoder=None
        _vectors.clear()
        return None
    finally:
        _lock.release()
