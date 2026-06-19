def figo_classification(x,y,w,h,img_size):

    center_y = y + h/2

    if center_y < img_size*0.3:
        return "Submucosal (FIGO 0-2)"

    elif center_y < img_size*0.6:
        return "Intramural (FIGO 3-4)"

    else:
        return "Subserosal (FIGO 5-6)"