from pathlib import Path
from hashlib import sha256
from collections import Counter
import json
import argparse
import statistics
import sys

import numpy as np

parser = argparse.ArgumentParser(description='동일 모델 FP32 CPU/GPU 반복 측정·전체 벡터·검색·이미지 보존 검증')
parser.add_argument('--out',required=True)
parser.add_argument('--optimized',required=True)
args = parser.parse_args()
lab = Path(args.out).resolve()
config = json.loads((lab/'config.json').read_text(encoding='utf-8'))
assert config['sleep_prevention']=='ES_CONTINUOUS|ES_SYSTEM_REQUIRED|ES_DISPLAY_REQUIRED'
assert json.loads((lab/'completed.json').read_text())['rounds'] == ['A1','B1','B2','A2']
rows = {name:json.loads((lab/(name+'.json')).read_text(encoding='utf-8')) for name in config['sequence']}
for name,row in rows.items():
    assert row['max_monitor_gap_seconds']<30
    assert row['body_forward_owner']==('SentenceTransformer' if name[0]=='A' else 'IntelGpuBody')
    assert row['completed'] and row['power_state_consistent']
    assert row['system_start']['ac']==row['system_end']['ac']==config['initial_system']['ac']
    assert row['documents']==124 and not row['failures']
    assert row['calls']['loader']==124 and row['calls']['text_inputs']==4476
    assert row['stats']['reused']==0 and row['stats']['analyzed']==124
    assert row['model_ids']==config['model_ids']
    assert row['vectors']==dict(doc=4635,img=4005)
    assert row['metadata_hash']==rows['A1']['metadata_hash']
    assert row['process_end']==config['process'] and row['scheme_end']==config['power_scheme']
    assert row['calls']['image_inputs']==2063
pair_results = []
for left_name,right_name in [('A1','B1'),('A2','B2'),('A1','A2'),('B1','B2')]:
    left,right = rows[left_name],rows[right_name]
    vector_info = {}
    with np.load(lab/left_name/'indexed-vectors.npz',allow_pickle=False) as a, np.load(lab/right_name/'indexed-vectors.npz',allow_pickle=False) as b:
        for kind in ('doc','img'):
            x,y = a[kind],b[kind]
            assert x.shape==y.shape
            np.testing.assert_allclose(x,y,atol=2e-6,rtol=1e-5)
            delta = (x-y).astype(np.float64)
            norm = np.linalg.norm(delta,axis=1)
            cosine = np.sum(x.astype(np.float64)*y,axis=1)/(np.linalg.norm(x.astype(np.float64),axis=1)*np.linalg.norm(y.astype(np.float64),axis=1))
            vector_info[kind] = dict(max_component_error=float(np.max(np.abs(delta))),
                                     max_l2_error=float(np.max(norm)),min_cosine=float(np.min(cosine)))
    exact,top1,top5,top10,total = 0,0,0,0,0
    max_score_error = 0.
    rank_changes,source_changes = [],[]
    for mode in left['search']:
        for query in left['search'][mode]:
            total += 1
            old,new = left['search'][mode][query],right['search'][mode][query]
            identity = lambda hit:hit['hash'] if mode=='hybrid' else hit['path']
            a,b = {identity(hit):hit for hit in old},{identity(hit):hit for hit in new}
            assert a.keys()==b.keys(),(left_name,right_name,mode,query)
            for key in a:
                error = abs(a[key]['score']-b[key]['score'])
                max_score_error = max(max_score_error,error)
                assert error<2e-5,(left_name,right_name,mode,query,error)
                if a[key]['source']!=b[key]['source']:
                    source_changes.append(dict(mode=mode,query=query,identity=key))
            ao,bo = [identity(hit) for hit in old],[identity(hit) for hit in new]
            exact += ao==bo
            top5 += ao[:5]==bo[:5]
            top10 += ao[:10]==bo[:10]
            top1 += bool(not ao or ao[0]==bo[0])
            if ao!=bo:
                position = {key:i for i,key in enumerate(bo)}
                gap = 0.
                for i,key in enumerate(ao):
                    for following in ao[i+1:]:
                        if position[key]>position[following]:
                            gap = max(gap,abs(a[key]['score']-a[following]['score']))
                rank_changes.append(dict(mode=mode,query=query,max_inverted_score_gap=gap))
    pair_results.append(dict(left=left_name,right=right_name,vectors=vector_info,
        comparisons=total,exact_orders=exact,top1_matches=top1,top5_matches=top5,top10_matches=top10,max_search_score_error=max_score_error,
        rank_changes=rank_changes,source_changes=source_changes))

times = {label:[rows[label+str(i)]['analysis_seconds'] for i in (1,2)] for label in ('A','B')}
medians = {key:statistics.median(value) for key,value in times.items()}
paired_savings = [rows['A'+str(i)]['analysis_seconds']-rows['B'+str(i)]['analysis_seconds'] for i in (1,2)]
status = ('all_optimized_faster_nonoverlapping' if max(times['B'])<min(times['A']) else
          'paired_positive_ranges_overlap' if all(value>0 for value in paired_savings) else
          'mixed_or_not_faster')
performance = dict(times=times,medians=medians,
    median_observed_reduction_percent=100*(1-medians['B']/medians['A']),
    paired_savings_seconds=paired_savings,status=status,
    stage_medians={kind:{label:statistics.median(rows[label+str(i)]['stage_seconds'][kind] for i in (1,2))
                  for label in ('A','B')} for kind in ('loader','images','body','preparation')})

# 타이밍이 끝난 뒤 원본 이미지 입력과 페이지 연결을 별도로 대조한다.
sys.path.insert(0,str(Path(args.optimized).resolve()))
from file_loader.document_loader import DocumentLoader
groups = {}
mode_counts,role_counts = Counter(),Counter()
image_count = 0
with np.load(rows['B1']['cache_path'],allow_pickle=False) as archive:
    meta = json.loads(archive['metadata'].tobytes().decode('utf-8'))
    by_path = {row['info']['file_path']:row for row in meta['files']}
    for path,digest in config['files'].items():
        hasher = sha256()
        with Path(path).open('rb') as stream:
            for data in iter(lambda:stream.read(1024*1024),b''):
                hasher.update(data)
        assert hasher.hexdigest()==digest,path
        chunks = [chunk for chunk in DocumentLoader().process_file(path) if chunk.image is not None]
        row = by_path[path]
        vectors = archive[row['image_key']]
        assert len(chunks)==len(row['image_chunks'])==len(vectors)
        role = 'documents' if Path(path).suffix.lower() in {'.pdf','.pptx'} else 'images'
        for index,(chunk,vector,stored) in enumerate(zip(chunks,vectors,row['image_chunks'])):
            actual = {name:getattr(chunk,name) for name in ('file_name','file_path','page_number','text','chunk_type')}
            assert actual==stored
            image = chunk.image
            mode_counts[image.mode] += 1
            role_counts[role] += 1
            assert image.mode=='RGB'
            fingerprint = sha256(str((image.mode,image.size)).encode('ascii'))
            fingerprint.update(image.getexif().tobytes())
            fingerprint.update(image.tobytes())
            key = (role,fingerprint.hexdigest())
            if key not in groups:
                groups[key] = dict(count=0,first_path=path,first_page=chunk.page_number,
                                   size=list(image.size),vector=vector.copy(),examples=[])
            group = groups[key]
            assert np.array_equal(group['vector'],vector),'같은 입력의 재사용 벡터가 달라졌습니다.'
            group['count'] += 1
            if len(group['examples'])<3:
                group['examples'].append(dict(path=path,page=chunk.page_number,index=index))
            image_count += 1
            image = None
        del chunks
assert image_count==4005 and len(groups)==2063
examples = []
for group in sorted(groups.values(),key=lambda group:-group['count'])[:8]:
    examples.append({key:value for key,value in group.items() if key!='vector'})
audit = dict(images=image_count,unique_inputs=len(groups),reused=image_count-len(groups),
             groups_with_duplicates=sum(group['count']>1 for group in groups.values()),
             mode_counts=dict(mode_counts),role_counts=dict(role_counts),
             all_file_page_metadata_preserved=True,all_repeated_input_vectors_bit_identical=True,
             largest_group_examples=examples)
result = dict(performance=performance,quality_pairs=pair_results,input_audit=audit,
              controls=dict(sequence=config['sequence'],threads=config['threads'],interop=config['interop'],
                            process=config['process'],power_scheme=config['power_scheme'],
                            cooldown_seconds=config['cooldown_seconds'],same_image_model=True,same_fp32_body_weights=True,body_runtimes=config['backends']))
(lab/'validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(performance=performance,quality=[{key:value for key,value in row.items() if key!='vectors'} for row in pair_results],
                     input_audit={key:value for key,value in audit.items() if key!='largest_group_examples'}),ensure_ascii=True,indent=2))
