"""본문끼리의 의미 비교에는 한국어 문장 모델을 사용한다."""
import numpy as np
from pathlib import Path
import warnings
from sentence_transformers import SentenceTransformer

from similarity.document_embedder import DocumentEmbedder


class SentenceDocumentEmbedder(DocumentEmbedder):
    """청크·검색 API는 유지하고 본문/본문 검색어 인코딩만 교체한다."""

    def __init__(self, model=None, model_name='jhgan/ko-sroberta-multitask', batch_size=8,
                 backend='auto', graph_directory=None):
        if batch_size < 1:
            raise ValueError('batch_size는 1 이상이어야 합니다.')
        self.batch_size = batch_size
        self.model = model if model is not None else SentenceTransformer(model_name)
        self.model.eval()
        if backend not in ('auto', 'torch', 'onnx'):
            raise ValueError('backend는 auto, torch 또는 onnx여야 한다.')
        self.backend = 'torch'
        self.runtime = None
        if backend == 'onnx' or (backend == 'auto' and model is None
                                 and self.model.device.type == 'cpu'):
            try:
                from connection.onnx_body import OnnxBodyEncoder
                directory = (graph_directory if graph_directory is not None else
                             Path(__file__).resolve().parents[1] / '.models' / 'body-onnx')
                self.runtime = OnnxBodyEncoder(self.model, directory)
                self.backend = 'onnx-fp32'
            except Exception as error:
                if backend == 'onnx':
                    raise
                warnings.warn(f'본문 ONNX 준비 실패: 기존 PyTorch 사용 ({error})', RuntimeWarning)
        self.chunks = []
        self.embeddings = None

    def _encode(self, text_list):
        if self.runtime is not None:
            return self.runtime.encode(text_list, self.batch_size)
        vectors = self.model.encode(text_list, batch_size=self.batch_size,
                                    convert_to_numpy=True, normalize_embeddings=True,
                                    show_progress_bar=False)
        return np.asarray(vectors, dtype=np.float32)
