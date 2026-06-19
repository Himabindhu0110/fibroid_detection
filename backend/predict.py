import tensorflow as tf
import cv2
import numpy as np

# Load models

classifier = tf.keras.models.load_model(
    "../models/classification/fibroid_model_v2.h5",
    compile=False
)

segmenter = tf.keras.models.load_model(
    "../models/segmentation/best_fibroid_model.h5",
    compile=False
)

# Compile functions for fast inference
@tf.function(reduce_retracing=True)
def run_classifier(img):
    return classifier(img, training=False)

@tf.function(reduce_retracing=True)
def run_segmenter(img):
    return segmenter(img, training=False)


IMG_SIZE_CLASS = 224
IMG_SIZE_SEG = 384

# Classifier preprocessing

def preprocess_classifier(image_path):

    img = cv2.imread(image_path)

    img = cv2.resize(img, (IMG_SIZE_CLASS, IMG_SIZE_CLASS))

    img = img / 255.0

    img = np.expand_dims(img, axis=0)

    # Convert to standard TF tensor input
    return tf.convert_to_tensor(img, dtype=tf.float32)


# Segmentation preprocessing

def preprocess_segment(image_path):

    img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)

    img = cv2.resize(img, (IMG_SIZE_SEG, IMG_SIZE_SEG))

    img = img / 255.0

    img = np.expand_dims(img, axis=-1)

    img = np.expand_dims(img, axis=0)

    return tf.convert_to_tensor(img, dtype=tf.float32)

# Fibroid detection

def detect_fibroid(img):
    
    pred = run_classifier(img)[0][0]

    confidence = float(pred)

    print(f"Classifier confidence: {confidence:.3f}")

    if confidence >= 0.80:
        return True, confidence
    else:
        return False, confidence

# Segmentation

def segment_fibroid(img):

    pred = run_segmenter(img)[0]

    mask = (pred.numpy() > 0.5).astype(np.uint8)

    return mask