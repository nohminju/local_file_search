"""본문끼리의 의미 비교에는 한국어 문장 모델을 사용한다."""
import numpy as np
from pathlib import Path
from sentence_transformers import SentenceTransformer

from similarity.document_embedder import DocumentEmbedder


class SentenceDocumentEmbedder(DocumentEmbedder):
    """청크·검색 API는 유지하고 본문/본문 검색어 인코딩만 교체한다."""

    def __init__(self, model=None, model_name='jhgan/ko-sroberta-multitask', batch_size=8,
                 use_gpu=None, gpu_cache_dir=None):
        if batch_size < 1:
            raise ValueError('batch_size는 1 이상이어야 합니다.')
        self.batch_size = batch_size
        self.model = model if model is not None else SentenceTransformer(model_name)
        self.model.eval()
        self.backend = 'torch'
        self.gpu_runner = None
        self.gpu_error = None
        self.torch_forward = getattr(self.model, 'forward', None)
        if use_gpu is True or (use_gpu is None and model is None and str(self.model.device) == 'cpu'):
            try:
                from connection.intel_gpu_body import IntelGpuBody
                directory = (gpu_cache_dir if gpu_cache_dir is not None else
                             Path(__file__).resolve().parents[1] / '.models' / 'body-gpu')
                self.gpu_runner = IntelGpuBody(self.model, directory, batch_size)
                self.model.forward = self.gpu_runner.forward
                self.backend = 'openvino-gpu-fp32'
            except Exception as error:
                self.gpu_error = str(error)
                if use_gpu is True:
                    raise
        self.chunks = []
        self.embeddings = None

    def encode_query(self, query):
        """본문과 같은 모델에 검색어 원문을 전달한다."""
        query = query.strip()
        if not query:
            return None
        return self._encode([query])

    def _encode(self, text_list):
        vectors = self.model.encode(text_list, batch_size=self.batch_size,
                                    convert_to_numpy=True, normalize_embeddings=True,
                                    show_progress_bar=False)
        return np.asarray(vectors, dtype=np.float32)
