"""이미지 중복 추론을 줄이되 픽셀·방향·인코더·청크 순서는 보존."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np
from PIL import Image

from connection.service import DocumentSearch


class ImageReuseTests(unittest.TestCase):
    def chunks(self, images):
        return [SimpleNamespace(image=image) for image in images]

    def test_identical_images_encode_once_and_restore_original_order(self):
        red = Image.new('RGB', (120, 120), 'red')
        blue = Image.new('RGB', (120, 120), 'blue')
        encoder = Mock()
        encoder.encode_batch.side_effect = lambda images: np.array([image.getpixel((0, 0))[:2] for image in images])
        cache = {}
        vectors = DocumentSearch._encode_images(encoder, self.chunks([red, blue, red.copy()]), cache)
        np.testing.assert_array_equal(vectors, [[255, 0], [0, 0], [255, 0]])
        self.assertEqual(len(encoder.encode_batch.call_args.args[0]), 2)
        DocumentSearch._encode_images(encoder, self.chunks([red.copy()]), cache)
        encoder.encode_batch.assert_called_once()
        red.putpixel((0, 0), (0, 255, 0))
        updated = DocumentSearch._encode_images(encoder, self.chunks([red]), cache)
        np.testing.assert_array_equal(updated, [[0, 255]])
        self.assertEqual(encoder.encode_batch.call_count, 2)

    def test_exif_orientation_is_part_of_reuse_identity(self):
        image = Image.new('RGB', (120, 120), 'red')
        rotated = image.copy()
        exif = Image.Exif()
        exif[274] = 6
        rotated.info['exif'] = exif.tobytes()
        encoder = Mock()
        encoder.encode_batch.return_value = np.array([[1., 0.], [0., 1.]])
        DocumentSearch._encode_images(encoder, self.chunks([image, rotated]), {})
        self.assertEqual(len(encoder.encode_batch.call_args.args[0]), 2)

    def test_distinct_encoders_do_not_share_results(self):
        chunks = self.chunks([Image.new('RGB', (120, 120))])
        first, second = Mock(), Mock()
        first.encode_batch.return_value = np.array([[1., 0.]])
        second.encode_batch.return_value = np.array([[0., 1.]])
        cache = {}
        a = DocumentSearch._encode_images(first, chunks, cache)
        b = DocumentSearch._encode_images(second, chunks, cache)
        np.testing.assert_array_equal(a, [[1., 0.]])
        np.testing.assert_array_equal(b, [[0., 1.]])

    def test_dimensions_are_part_of_reuse_identity(self):
        images = [Image.new('RGB', size) for size in ((2, 4), (4, 2))]
        self.assertEqual(images[0].tobytes(), images[1].tobytes())
        encoder = Mock()
        encoder.encode_batch.return_value = np.array([[1., 0.], [0., 1.]])
        DocumentSearch._encode_images(encoder, self.chunks(images), {})
        self.assertEqual(len(encoder.encode_batch.call_args.args[0]), 2)

    def test_incomplete_batch_is_not_saved_as_valid_reuse(self):
        chunks = self.chunks([Image.new('RGB', (120, 120), color) for color in ('red', 'blue')])
        encoder = Mock()
        encoder.encode_batch.return_value = np.array([[1., 0.]])
        cache = {}
        with self.assertRaisesRegex(ValueError, '이미지 벡터 수'):
            DocumentSearch._encode_images(encoder, chunks, cache)
        self.assertEqual(cache, {})
