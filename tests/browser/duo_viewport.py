"""Geometry fixtures shared by the standalone app, sign-in and Poster."""

# width, height, safe areas (top, right, bottom, left), optional protected fold
POSES = [
    (382, 580, (26, 34, 20, 0), None),
    (466, 678, (0, 84, 34, 0), None),
    (678, 466, (20, 0, 24, 0), None),
    (678, 340, (0, 0, 21, 54), None),
    (678, 340, (0, 54, 21, 0), None),
    (669, 951, (34, 0, 20, 0), None),
    (951, 669, (26, 0, 20, 0), None),
    (951, 669, (26, 0, 20, 0), "book"),
    (669, 951, (26, 0, 20, 0), "tabletop"),
    (320, 568, (24, 0, 16, 0), None),
]


def resize(page, pose):
    width, height, insets, mode = pose
    page.set_viewport_size(dict(width=width, height=height))
    if page.context.browser.browser_type.name == "chromium":
        # Styles can also read the insets straight from the device.
        page.context.new_cdp_session(page).send("Emulation.setSafeAreaInsetsOverride", dict(
            insets=dict(zip(("top", "right", "bottom", "left"), insets))))
    page.evaluate("""async ([insets, mode]) => {
        const tick = () => new Promise(requestAnimationFrame);
        const root = document.documentElement;
        const w = innerWidth, h = innerHeight;
        const segments = mode === 'book'
            ? [new DOMRect(w / 2, 0, w / 2, h), new DOMRect(0, 0, w / 2, h)]
            : mode === 'tabletop'
                ? [new DOMRect(0, h / 2, w, h / 2), new DOMRect(0, 0, w, h / 2)]
                : [];
        Object.defineProperty(window, 'viewport', {value: {segments}, configurable: true});
        ['top', 'right', 'bottom', 'left'].forEach((side, i) =>
            root.style.setProperty('--safe-' + side, insets[i] + 'px'));
        window.dispatchEvent(new Event('resize'));
        await tick();
        await tick();
        // Flush the new size and safe-area styles before sampling the top layer.
        root.getBoundingClientRect();
        await tick();
    }""", [insets, mode])
    assert page.locator("html").get_attribute("data-duo") == mode


def check_geometry(page, selector, pose):
    width, height, (top, right, bottom, left), mode = pose
    box = page.locator(selector).evaluate("el => el.getBoundingClientRect().toJSON()")
    assert box, (pose, selector)
    x1, y1 = box["x"], box["y"]
    x2, y2 = x1 + box["width"], y1 + box["height"]
    assert left - 1 <= x1 < x2 <= width - right + 1, (pose, selector, box)
    assert top - 1 <= y1 < y2 <= height - bottom + 1, (pose, selector, box)
    if mode == "book":
        assert x2 <= width / 2 - 19 or x1 >= width / 2 + 19, (selector, box)
    if mode == "tabletop":
        assert y2 <= height / 2 - 19 or y1 >= height / 2 + 19, (selector, box)
    return box


def check_rail_button(page, selector, pose):
    """Controls may use the vertical system strip only below the camera."""
    width, height, (top, right, bottom, left), _ = pose
    side = page.locator("html").get_attribute("data-side-nav")
    assert side in ("left", "right"), pose
    box, center, reachable = page.locator(selector).evaluate("""el => {
        const rail = document.querySelector('.mr-inner').getBoundingClientRect();
        const r = el.getBoundingClientRect();
        const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
        return [r.toJSON(), rail.x + rail.width / 2, el.contains(hit)];
    }""")
    assert 0 <= box["left"] < box["right"] <= width + 1, (pose, selector, box)
    assert max(top, 174 if max(left, right) >= 64 else 0) <= box["top"]
    assert box["bottom"] <= height - bottom + 1, (pose, selector, box)
    assert min(box["width"], box["height"]) >= 44, (pose, selector, box)
    assert abs(box["x"] + box["width"] / 2 - center) <= 1, (pose, selector, box, center)
    assert (center < 80 if side == "left" else center > width - 80)
    assert reachable, (pose, selector, box)
    return box
