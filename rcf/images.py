from functools import lru_cache

import cv2


@lru_cache(maxsize=64)
def load_bgr(path):
    image = cv2.imread(str(path))
    if image is None:
        raise FileNotFoundError(f"could not read image: {path}")
    image.flags.writeable = False
    return image


@lru_cache(maxsize=64)
def load_rgb(path):
    image = cv2.cvtColor(load_bgr(path), cv2.COLOR_BGR2RGB)
    image.flags.writeable = False
    return image


def clear():
    load_bgr.cache_clear()
    load_rgb.cache_clear()
