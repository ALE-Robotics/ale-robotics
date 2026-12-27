"""Calibrate the cart-mounted overview camera and measure rail position from ordinary BGR images.

Pass the decoded three-channel images and the contents of site.json. Distances are metres.
The camera mount is constant within one row. Recalibrate when starting another row.
"""
import cv2
import numpy as np


def _patch_rgb(image, projected, radius):
    values = []
    for u, v in np.rint(projected).astype(int):
        if not (radius <= u < image.shape[1] - radius and radius <= v < image.shape[0] - radius):
            return None
        area = image[v - radius:v + radius + 1, u - radius:u + radius + 1]
        values.append(np.median(area.reshape(-1, 3), axis=0)[::-1])
    return np.array(values)


def _oriented_corners(image, camera, grid, square_centres, white, grey_centres, height):
    K = np.asarray(camera["K"], dtype=float)
    nominal = (np.column_stack((grid, np.full(len(grid), height))) - camera["pos"]) @ np.asarray(camera["R"])
    pixels = nominal @ K.T
    pixels = pixels[:, :2] / pixels[:, 2:3]
    x, y = np.maximum(0, np.floor(pixels.min(axis=0) - 110).astype(int))
    right, bottom = np.minimum(image.shape[1::-1], np.ceil(pixels.max(axis=0) + 110).astype(int))
    if right <= x or bottom <= y:
        return None
    gray = cv2.cvtColor(image[y:bottom, x:right], cv2.COLOR_BGR2GRAY)
    nx, ny = len(np.unique(grid[:, 0])), len(np.unique(grid[:, 1]))
    found, corners = cv2.findChessboardCornersSB(gray, (nx, ny), cv2.CALIB_CB_NORMALIZE_IMAGE)
    if not found:
        return None
    corners = corners.reshape(ny, nx, 2) + [x, y]
    candidates = []
    for row_step in (-1, 1):
        for col_step in (-1, 1):
            points = corners[::row_step, ::col_step].reshape(-1, 2)
            homography, _ = cv2.findHomography(grid, points, 0)
            if homography is None:
                continue

            def project(planar):
                return cv2.perspectiveTransform(planar.reshape(1, -1, 2), homography)[0]

            if np.max(np.linalg.norm(project(grid) - points, axis=1)) > 1.2:
                continue
            ink = _patch_rgb(image, project(square_centres), 1)
            greys = _patch_rgb(image, project(grey_centres), 2)
            if ink is None or greys is None:
                continue
            intensity = ink.mean(axis=1)
            dark, light = np.median(intensity[~white]), np.median(intensity[white])
            correct = ((intensity > (light + dark) / 2) == white).mean()
            if light - dark >= 20 and correct >= .75 and np.all(np.diff(greys.mean(axis=1)) <= -4):
                candidates.append(points)
    return candidates[0] if len(candidates) == 1 else None


def solve_mount(images, site):
    """Return (world-to-camera rotation in cart coordinates, camera origin in cart coordinates), or None."""
    camera = site["cameras"]["overview"]
    plate, card = site["calibration_plate"], site["color_card"]
    nx, ny = plate["squares"]
    origin = np.array(plate["origin"][:2])
    size = plate["square"]
    grid = np.float32([origin + [i*size, j*size] for j in range(1, ny) for i in range(1, nx)])
    centres = np.float32([origin + [(i+.5)*size, (j+.5)*size] for j in range(ny) for i in range(nx)])
    white = np.array([(i + j) % 2 == 1 for j in range(ny) for i in range(nx)])
    greys = np.float32([np.array(card["origin"][:2]) + [i*card["pitch"] + card["patch"]/2, card["patch"]/2]
                        for i in range(4)])
    height = plate["origin"][2]
    obj = np.column_stack((grid, np.full(len(grid), height)))
    K = np.asarray(camera["K"], dtype=float)
    fit = np.arange(len(grid)) % 3 != 0
    accepted = []
    for image in images:
        points = _oriented_corners(image, camera, grid, centres, white, greys, height)
        if points is None:
            continue
        ok, rv, tv = cv2.solvePnP(obj[fit], points[fit], K, None, flags=cv2.SOLVEPNP_ITERATIVE)
        if not ok:
            continue
        predicted = cv2.projectPoints(obj[~fit], rv, tv, K, None)[0][:, 0]
        if np.max(np.linalg.norm(predicted - points[~fit], axis=1)) > 1.25:
            continue
        rotation = cv2.Rodrigues(rv)[0]
        ranges = (obj @ rotation.T + tv.ravel())[:, 2]
        if np.all(ranges > 0):
            accepted.append(points)
    if not accepted:
        return None
    ok, rv, tv = cv2.solvePnP(obj, np.median(accepted, axis=0), K, None, flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok:
        return None
    rotation = cv2.Rodrigues(rv)[0]
    return rotation, -rotation.T @ tv.ravel()


def cart_position(image, site, mount):
    """Return (rail position in metres, number of accepted surveyed markers), or None."""
    if mount is None:
        return None
    R, C = mount
    K = np.asarray(site["cameras"]["overview"]["K"], dtype=float)
    survey = site["row_markers"]
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, survey["dictionary"]))
    corners, ids, _ = cv2.aruco.ArucoDetector(dictionary).detectMarkers(image)
    if ids is None:
        return None
    positions = []
    for marker, corner in zip(ids.ravel(), corners):
        if not 0 <= marker < survey["count"]:
            continue
        points = np.column_stack((corner.reshape(4, 2), np.ones(4)))
        centre = np.cross(np.cross(points[0], points[2]), np.cross(points[1], points[3]))
        if abs(centre[2]) < 1e-8:
            continue
        uv = centre[:2] / centre[2]
        normal = np.linalg.solve(K, [*uv, 1])[:2]
        target = [survey["x"], survey["first_y"] + marker*survey["pitch"], survey["z"]]
        fixed = R @ (target - C)
        axis = R[:, 1]
        design = axis[:2] - normal*axis[2]
        denominator = design @ design
        if denominator < 1e-8:
            continue
        offset = (design @ (fixed[:2] - normal*fixed[2])) / denominator
        projected = K @ (fixed - offset*axis)
        if projected[2] > 0 and np.linalg.norm(projected[:2]/projected[2] - uv) <= 2:
            positions.append(float(offset))
    return (float(np.median(positions)), len(positions)) if len(positions) >= 2 else None
