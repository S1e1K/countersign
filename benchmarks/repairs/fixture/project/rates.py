def hire_cents(days: int, cameras: int) -> int:
    camera_days = days * cameras
    rate = 1250 if camera_days <= 3 else 750
    return camera_days * rate
