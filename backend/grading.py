def fibroid_grading(length, width):
    
    # Small
    if length < 3 and width < 3:
        return "Small Fibroid"

    # Large
    elif length > 5 and width > 5:
        return "Large Fibroid"

    # Medium
    else:
        return "Medium Fibroid"