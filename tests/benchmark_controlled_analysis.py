"""같은 모델 객체로 A-B-B-A 순서의 최초 파일 분석을 비교하는 수동 도구."""
from pathlib import Path
from hashlib import sha256
import argparse
import gc
import importlib.util
import json
import os
import sys
import threading
import time
from importlib.metadata import version

os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'
parser = argparse.ArgumentParser()
parser.add_argument('--baseline',required=True)
parser.add_argument('--optimized',required=True)
parser.add_argument('--folder',required=True)
parser.add_argument('--out',required=True)
parser.add_argument('--threads',type=int,default=12)
parser.add_argument('--cooldown',type=int,default=60)
args = parser.parse_args()
os.environ['OMP_NUM_THREADS'] = str(args.threads)
os.environ['MKL_NUM_THREADS'] = str(args.threads)
sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')
from controlled_system_state import fixed_process_state, scheme, sample, utilization
roots = {label:Path(value).resolve() for label,value in [('A',args.baseline),('B',args.optimized)]}
folder, out = Path(args.folder).resolve(),Path(args.out).resolve()
out.mkdir(parents=True,exist_ok=True)
assert args.threads > 0 and args.cooldown >= 0
assert not (out/'A1.json').exists(), '기존 측정 결과를 덮어쓰지 않는다.'
state = dict(round='setup',phase='라이브러리·모델 준비')
started = time.perf_counter()
lock = threading.Lock()
log = (out/'protocol.log').open('w',encoding='utf-8')
def emit(message):
    line = f'{time.perf_counter()-started:.1f}s [{state["round"]}] {message}'
    with lock:
        print(line,flush=True)
        log.write(line+'\n')
        log.flush()
def report(message):
    state['phase'] = message
    emit(message)
heartbeat_stop = threading.Event()
def heartbeat():
    while not heartbeat_stop.wait(20):
        emit('진행 중: '+state['phase'])
heartbeat_thread = threading.Thread(target=heartbeat,daemon=True)
heartbeat_thread.start()
import numpy as np
import torch
torch.set_num_threads(args.threads)
torch.set_num_interop_threads(args.threads)
sys.path.insert(0,str(roots['B']))
import faiss
faiss.omp_set_num_threads(args.threads)
from app import build_service
from connection.service import DocumentSearch as OptimizedSearch
from connection.analysis_cache import AnalysisCache
from file_loader.document_loader import DocumentLoader,DocumentScanner
from database.faiss import FaissManager
from database.manager import Repository

spec = importlib.util.spec_from_file_location('controlled_baseline_service',roots['A']/'connection/service.py')
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
classes = {'A':module.DocumentSearch,'B':OptimizedSearch}
products = {'connection','database','file_encoder','file_loader','gui','query_encoder','similarity'}
source_hashes = {}
for label,root in roots.items():
    source_hashes[label] = {p.relative_to(root).as_posix():sha256(p.read_bytes()).hexdigest()
        for p in root.rglob('*.py') if '__pycache__' not in p.parts
        and (p.relative_to(root).as_posix()=='app.py' or p.relative_to(root).parts[0] in products)}
assert source_hashes['A'].keys() == source_hashes['B'].keys()
assert [name for name in source_hashes['A'] if source_hashes['A'][name] != source_hashes['B'][name]] == ['connection/service.py']
process_state, power_scheme = fixed_process_state(),scheme()
holder = build_service(cache_dir=out/'unused-holder-cache',progress=report)
assert holder.ocr_extractor is None
assert holder.image_encoder.batch_size == holder.document_embedder.batch_size == 8
assert str(holder.image_encoder.device) == str(holder.document_embedder.model.device) == 'cpu'
assert not holder.image_encoder.model.training and not holder.document_embedder.model.training
holder.repository = None
gc.collect()
holder.session_directory.cleanup()
files = list(DocumentScanner(str(folder)).scan_files())
def file_digest(path):
    digest = sha256()
    with Path(path).open('rb') as stream:
        for data in iter(lambda:stream.read(1024*1024),b''):
            digest.update(data)
    return digest.hexdigest()
corpus = {path:file_digest(path) for path in files}
warm_images,warm_texts = [],[]
for path in files:
    chunks = DocumentLoader().process_file(path)
    warm_images.extend(c.image for c in chunks if c.image is not None)
    warm_texts.extend(c.text for c in holder.text_preparer.prepare([c for c in chunks if c.text.strip()]))
    warm_images,warm_texts = warm_images[:8],warm_texts[:8]
    if len(warm_images)==len(warm_texts)==8:
        break
del chunks
model_ids = dict(image=id(holder.image_encoder.model),body=id(holder.document_embedder.model))
config = dict(sequence=['A1','B1','B2','A2'],folder=str(folder),files=corpus,source_hashes=source_hashes,
    threads=args.threads,interop=torch.get_num_interop_threads(),faiss_threads=faiss.omp_get_max_threads(),
    process=process_state,power_scheme=power_scheme,initial_system=sample(),cooldown_seconds=args.cooldown,
    warm_images=len(warm_images),warm_texts=len(warm_texts),model_ids=model_ids,
    image_preprocessing=repr(holder.image_encoder.preprocess),
    packages={name:version(name) for name in ('torch','numpy','open_clip_torch','sentence-transformers','transformers','pypdf','python-pptx','Pillow')})
(out/'config.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
active = None
image_encode = holder.image_encoder.encode_batch
body_encode = holder.document_embedder.embed_chunks
prepare = holder.text_preparer.prepare
def timed(kind,function,values):
    wall,cpu = time.perf_counter(),time.process_time()
    result = function(values)
    active['stage_seconds'][kind] += time.perf_counter()-wall
    active['stage_cpu_seconds'][kind] += time.process_time()-cpu
    return result
def image_spy(images):
    active['calls']['image_inputs'] += len(images)
    active['calls']['image_calls'] += 1
    return timed('images',image_encode,images)
def body_spy(chunks):
    active['calls']['text_inputs'] += len(chunks)
    return timed('body',body_encode,chunks)
def prepare_spy(chunks):
    return timed('preparation',prepare,chunks)
holder.image_encoder.encode_batch = image_spy
holder.document_embedder.embed_chunks = body_spy
holder.text_preparer.prepare = prepare_spy
queries = ['a cat','a dog','fruit','Dummy PDF file','Adding Images to Articles','Lorem ipsum dolor sit amet',
           'dynamic programming','relational database primary and foreign keys','logistic regression',
           'user journey map','a pizza','an airplane']
completed = []
try:
    for name in config['sequence']:
        state['round'] = name
        result = dict(round=name,variant=name[0],completed=False)
        samples,monitor_stop = [],threading.Event()
        service = None
        try:
            report('파일 검증·공통 준비')
            assert list(DocumentScanner(str(folder)).scan_files()) == files
            assert {path:file_digest(path) for path in files} == corpus
            assert fixed_process_state() == process_state and scheme() == power_scheme
            holder.document_embedder.chunks = []
            holder.document_embedder.embeddings = None
            gc.collect()
            report(f'고정 휴지 시간 {args.cooldown}초')
            for _ in range(args.cooldown):
                time.sleep(1)
            report('같은 이미지 8개·본문 8개로 모델 준비 동작')
            torch.manual_seed(0)
            np.random.seed(0)
            image_encode(warm_images)
            holder.document_embedder._encode(warm_texts)
            run_dir = out/name
            run_dir.mkdir()
            loader = DocumentLoader()
            load = loader.process_file
            cache = AnalysisCache(run_dir/'cache',profile='controlled-'+source_hashes[name[0]]['connection/service.py'])
            assert not cache.path_for(folder).exists()
            service = classes[name[0]](loader,holder.image_encoder,holder.document_encoder,
                holder.document_embedder,holder.query_encoder,Repository(str(run_dir/'metadata.db')),
                FaissManager(768,512),text_preparer=holder.text_preparer,ocr_extractor=None,
                image_query_translator=holder.image_query_translator,
                document_query_translator=holder.document_query_translator,analysis_cache=cache)
            active = dict(calls=dict(loader=0,loaded_paths=[],image_inputs=0,image_calls=0,text_inputs=0),
                          stage_seconds={key:0. for key in ('loader','images','body','preparation')},
                          stage_cpu_seconds={key:0. for key in ('loader','images','body','preparation')})
            def load_spy(path,original=load):
                active['calls']['loader'] += 1
                active['calls']['loaded_paths'].append(path)
                return timed('loader',original,path)
            loader.process_file = load_spy
            def monitor():
                while not monitor_stop.wait(5):
                    samples.append(sample())
            system_start = sample()
            worker = threading.Thread(target=monitor,daemon=True)
            worker.start()
            start = time.perf_counter()
            documents,failures = service.analyze(folder,progress=report)
            elapsed = time.perf_counter()-start
            system_end = sample()
            monitor_stop.set()
            worker.join(timeout=2)
            result.update(active,analysis_seconds=elapsed,stats=service.analysis_stats,
                failures=[(str(path),reason) for path,reason in failures],documents=len(documents),
                system_start=system_start,system_end=system_end,system_samples=samples,
                utilization=utilization(system_start,system_end),scheme_end=scheme(),process_end=fixed_process_state(),
                model_ids=dict(image=id(holder.image_encoder.model),body=id(holder.document_embedder.model)),
                cache_path=str(cache.path_for(folder)),vectors={k:len(v) for k,v in service.vector_index.chunk_metas.items()})
            assert result['model_ids']==model_ids
            assert result['process_end']==process_state and result['scheme_end']==power_scheme
            assert len(documents)==len(files) and not failures
            assert result['stats']['reused']==0 and result['stats']['analyzed']==len(files)
            result['power_state_consistent'] = all(s['ac']==system_start['ac'] for s in [system_end]+samples)
            assert result['power_state_consistent']
            result['metadata_hash'] = sha256(json.dumps(service.vector_index.chunk_metas,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            arrays = {key:index.reconstruct_n() for key,index in service.vector_index.indices.items()}
            np.savez(run_dir/'indexed-vectors.npz',**arrays)
            result['vector_hashes'] = {key:sha256(value.tobytes()).hexdigest() for key,value in arrays.items()}
            del arrays
            report('분석 완료·같은 12개 영어 질의의 전체 후보 기록')
            result['search'] = {mode:{q:[dict(path=info.file_path,hash=info.file_hash,score=float(score),source=hit.source)
                for hit in service.search(q,top_k=len(files)+1,mode=mode) for info,score in [hit]] for q in queries}
                for mode in ('documents','images','hybrid')}
            result['completed'] = True
            completed.append(name)
            emit(json.dumps(dict(round=name,seconds=elapsed,calls={k:v for k,v in result['calls'].items() if k!='loaded_paths'},
                                 stages=result['stage_seconds'],utilization=result['utilization']),ensure_ascii=False))
        finally:
            monitor_stop.set()
            (out/(name+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            if service is not None:
                service.repository = None
            service = None
            holder.document_embedder.chunks = []
            holder.document_embedder.embeddings = None
            gc.collect()
    for label,root in roots.items():
        assert all(sha256((root/path).read_bytes()).hexdigest()==digest for path,digest in source_hashes[label].items())
    (out/'completed.json').write_text(json.dumps(dict(rounds=completed),indent=2),encoding='utf-8')
finally:
    heartbeat_stop.set()
    heartbeat_thread.join(timeout=2)
    log.close()
