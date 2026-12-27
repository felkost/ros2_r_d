"""Find tilt and scale of the robot camera from marks on the floor.

    python piracer/laptop/camera_calibration.py <mark>:<row> <mark>:<row> ...

<mark> is the distance from the front bumper in mm, <row> the pixel row of that mark
in a 1296x972 picture taken with --rotation 180. Give at least 4 marks.
"""
import math
import sys

LENS_HEIGHT = 113.5     # mm, floor to the centre of the lens
LENS_TO_BUMPER = 49.0   # mm, the lens is this far behind the front bumper
IMAGE_HEIGHT = 972
CENTRE_ROW = IMAGE_HEIGHT / 2  # assumption: the optical centre is the image centre


def fit(marks):
    """Return tilt (rad) and scale (px/rad) for row = CENTRE_ROW + scale * (angle - tilt)."""
    angles = [math.atan2(LENS_HEIGHT, mark + LENS_TO_BUMPER) for mark, _ in marks]
    rows = [row for _, row in marks]
    mean_angle, mean_row = sum(angles) / len(angles), sum(rows) / len(rows)
    scale = (sum((a - mean_angle) * (r - mean_row) for a, r in zip(angles, rows))
             / sum((a - mean_angle) ** 2 for a in angles))
    return mean_angle - (mean_row - CENTRE_ROW) / scale, scale


def distance(row, tilt, scale):
    """Distance from the bumper in mm for a pixel row; infinite at the horizon and above."""
    angle = tilt + (row - CENTRE_ROW) / scale
    return LENS_HEIGHT / math.tan(angle) - LENS_TO_BUMPER if angle > 0 else math.inf


def main():
    try:
        marks = [tuple(map(float, item.split(":"))) for item in sys.argv[1:]]
        valid = (len({mark for mark, _ in marks}) >= 4
                 and all(mark >= 0 and 0 <= row < IMAGE_HEIGHT for mark, row in marks))
    except ValueError:
        valid = False
    if not valid:
        sys.exit(__doc__)
    tilt, scale = fit(marks)
    if scale <= 0:
        sys.exit("Rows must grow towards the robot: check the marks and --rotation 180.")
    print(f"tilt {math.degrees(tilt):.1f} deg, scale {scale:.0f} px/rad")
    print("mark mm  calculated mm  error mm")
    for mark, row in sorted(marks):
        result = distance(row, tilt, scale)
        print(f"{mark:7.0f}  {result:13.0f}  {result - mark:8.0f}")


if __name__ == "__main__":
    main()
