import cv2
import os

from predict import preprocess_classifier,preprocess_segment,detect_fibroid,segment_fibroid
from measure import analyze_fibroid
from figo import figo_classification
from grading import fibroid_grading
from report import generate_pdf

IMG_SIZE = 384
RESULTS_FOLDER = os.path.join(os.path.dirname(__file__), "results")


def draw_bbox(image_path,x,y,w,h, filename):

    img = cv2.imread(image_path)

    img = cv2.resize(img,(IMG_SIZE,IMG_SIZE))

    cv2.rectangle(img,(x,y),(x+w,y+h),(0,0,255),2)

    output_filename = f"bbox_{filename}.jpg"
    output_path = os.path.join(RESULTS_FOLDER, output_filename)

    cv2.imwrite(output_path,img)

    return output_path, output_filename


def run_pipeline(image_path, filename):

    print("\nRunning Fibroid Detection Pipeline\n")

    img_class = preprocess_classifier(image_path)

    fibroid_present,confidence = detect_fibroid(img_class)

    if not fibroid_present:

        print("Confidence too low → No fibroid")

        report_filename = f"report_{filename}.pdf"
        pdf_path = os.path.join(RESULTS_FOLDER, report_filename)
        # Generate a "No Fibroid Detected" report
        from report import generate_negative_pdf
        generate_negative_pdf(confidence, image_path, pdf_path)

        return {
            "status":"No fibroid detected",
            "confidence":round(confidence,3),
            "pdf_url": f"/report/{report_filename}"
        }

    print("Classifier detected fibroid → verifying with segmentation")

    img_seg = preprocess_segment(image_path)

    mask = segment_fibroid(img_seg)

    result = analyze_fibroid(mask)

    if result is None:

        print("Segmentation failed → No fibroid")
        report_filename = f"report_{filename}.pdf"
        pdf_path = os.path.join(RESULTS_FOLDER, report_filename)
        from report import generate_negative_pdf
        generate_negative_pdf(confidence, image_path, pdf_path)

        return {
            "status":"No fibroid detected",
            "confidence":round(confidence,3),
            "pdf_url": f"/report/{report_filename}"
        }

    x,y,w,h,length,width,area = result

    figo = figo_classification(x,y,w,h,IMG_SIZE)

    grade = fibroid_grading(length,width)

    bbox_path, bbox_filename = draw_bbox(image_path,x,y,w,h, filename)
    
    report_filename = f"report_{filename}.pdf"
    pdf_path = os.path.join(RESULTS_FOLDER, report_filename)

    generate_pdf(length,width,area,figo,grade,confidence,image_path,bbox_path, pdf_path)

    return {

        "status":"Fibroid detected",
        "confidence":round(confidence,3),
        "length_cm":round(length,2),
        "width_cm":round(width,2),
        "area_cm2":round(area,2),
        "grade":grade,
        "figo":figo,
        "pdf_url": f"/report/{report_filename}",
        "bbox_url": f"/result_image/{bbox_filename}"
    }


if __name__ == "__main__":

    image_path = os.path.join(os.path.dirname(__file__), "test2.jpeg")
    filename = "test2.jpeg"

    result = run_pipeline(image_path, filename)

    print("\nFinal Result:")
    print(result)
    
    # Cleanup for manual run to adhere to "no local storage" rule
    if "bbox_url" in result:
        bbox_path = os.path.join(RESULTS_FOLDER, result['bbox_url'].split('/')[-1])
        if os.path.exists(bbox_path):
            os.remove(bbox_path)
    if "pdf_url" in result:
        pdf_path = os.path.join(RESULTS_FOLDER, result['pdf_url'].split('/')[-1])
        if os.path.exists(pdf_path):
            os.remove(pdf_path)