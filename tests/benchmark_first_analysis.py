"""실제 모델의 최초 분석·재사용 시간과 벡터·검색 결과 기록. 수동 실행용."""
from pathlib import Path
import argparse
import gc
import json
import os
import sys
import threading
import time
from hashlib import sha256

os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'
sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')
parser = argparse.ArgumentParser()
parser.add_argument('phase')
parser.add_argument('--source', default=str(Path(__file__).resolve().parents[1]))
parser.add_argument('--folder', required=True)
parser.add_argument('--output', required=True)
parser.add_argument('--cache', required=True)
args = parser.parse_args()
lab = Path(args.output).expanduser().resolve().parent
lab.mkdir(parents=True, exist_ok=True)
root = Path(args.source).expanduser().resolve()
folder = Path(args.folder).expanduser().resolve()
sys.path.insert(0, str(root))
started = time.perf_counter()
stop = threading.Event()
stage = '라이브러리·모델 준비'
log = (lab / (args.phase + '.log')).open('w', encoding='utf-8')
def emit(text):
    line = f'{time.perf_counter()-started:.1f}s {text}'
    print(line, flush=True)
    log.write(line+'\n')
    log.flush()
def report(message):
    global stage
    stage = message
    emit(message)
def heartbeat():
    while not stop.wait(20):
        emit(f'진행 중: {stage} / CPU {time.process_time():.1f}초')
heartbeat_thread = threading.Thread(target=heartbeat, daemon=True)
heartbeat_thread.start()
import numpy as np
import torch
from app import build_service
protected = {name: sha256((root / name).read_bytes()).hexdigest() for name in (
    'connection/translator.py', 'similarity/document_embedder.py',
    'connection/sentence_document_embedder.py', 'query_encoder/text_encoder.py',
    'file_encoder/image_encoder.py', 'file_encoder/document_encoder.py', 'file_encoder/ocr_extractor.py')}
assert all(sha256((root / name).read_bytes()).hexdigest() == digest for name,digest in protected.items())
result = dict(phase=args.phase, source=str(root), folder=str(folder), completed=False)
service = None
try:
    service = build_service(progress=report, cache_dir=args.cache)
    if not args.phase.endswith('warm') and service.analysis_cache.path_for(folder).exists():
        raise ValueError('최초 분석 비교에는 빈 캐시 폴더를 지정하세요.')
    calls = dict(loader=0, loaded_paths=[], image_inputs=0, image_calls=0, text_inputs=0)
    seconds = dict(loader=0., images=0., body=0., preparation=0.)
    load = service.loader.process_file
    def load_timed(path):
        calls['loader'] += 1
        calls['loaded_paths'].append(path)
        start = time.perf_counter()
        value = load(path)
        seconds['loader'] += time.perf_counter()-start
        return value
    service.loader.process_file = load_timed
    image_encode = service.image_encoder.encode_batch
    def images_timed(images):
        calls['image_inputs'] += len(images)
        calls['image_calls'] += 1
        start = time.perf_counter()
        value = image_encode(images)
        seconds['images'] += time.perf_counter()-start
        return value
    service.image_encoder.encode_batch = images_timed
    body_encode = service.document_embedder.embed_chunks
    def body_timed(chunks):
        calls['text_inputs'] += len(chunks)
        start = time.perf_counter()
        value = body_encode(chunks)
        seconds['body'] += time.perf_counter()-start
        return value
    service.document_embedder.embed_chunks = body_timed
    prepare = service.text_preparer.prepare
    def prepare_timed(chunks):
        start = time.perf_counter()
        value = prepare(chunks)
        seconds['preparation'] += time.perf_counter()-start
        return value
    service.text_preparer.prepare = prepare_timed
    start = time.perf_counter()
    documents, failures = service.analyze(folder, progress=report)
    result.update(analysis_seconds=time.perf_counter()-start, stats=service.analysis_stats,
                  failures=[(str(path), reason) for path,reason in failures], calls=calls, stage_seconds=seconds,
                  documents=len(documents), threads=torch.get_num_threads(),
                  cache_path=str(service.analysis_cache.path_for(folder)), profile=service.analysis_cache.profile)
    result['vector_hashes'] = {k: sha256(index.reconstruct_n().tobytes()).hexdigest() if index is not None else None
                               for k,index in service.vector_index.indices.items()}
    result['vectors'] = {k: len(v) for k,v in service.vector_index.chunk_metas.items()}
    result['metadata_hash'] = sha256(json.dumps(service.vector_index.chunk_metas, sort_keys=True,
                                        ensure_ascii=False).encode()).hexdigest()
    queries = ['a cat', 'a dog', 'fruit', 'Dummy PDF file', 'Adding Images to Articles',
               'Lorem ipsum dolor sit amet', 'dynamic programming', 'relational database primary and foreign keys',
               'logistic regression', 'user journey map', 'a pizza', 'an airplane']
    result['search'] = {mode: {q: [dict(path=info.file_path, score=float(score), source=hit.source)
                                    for hit in service.search(q, top_k=200, mode=mode) for info,score in [hit]]
                              for q in queries} for mode in ('documents','images','hybrid')}
    assert not failures
    if args.phase.endswith('warm'):
        assert result['stats']['reused'] == len(documents) and result['stats']['analyzed'] == 0
        assert calls['loader'] == calls['image_inputs'] == calls['text_inputs'] == 0
    else:
        assert result['stats']['reused'] == 0 and result['stats']['analyzed'] == len(documents)
    result['protected_unchanged'] = all(sha256((root / n).read_bytes()).hexdigest() == d for n,d in protected.items())
    assert result['protected_unchanged']
    result['completed'] = True
    summary = {key: result[key] for key in ('analysis_seconds', 'stats', 'calls', 'stage_seconds', 'vectors')}
    summary['calls'] = {key: value for key, value in calls.items() if key != 'loaded_paths'}
    emit(json.dumps(summary, ensure_ascii=False))
finally:
    stop.set()
    heartbeat_thread.join(timeout=1)
    result['total_seconds'] = time.perf_counter()-started
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if service is not None:
        service.repository = None
        gc.collect()
        service.session_directory.cleanup()
    log.close()
