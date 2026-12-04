#ifndef STRONGHOLD_POINTER_EDGES_H
#define STRONGHOLD_POINTER_EDGES_H
#include <math.h>

/* Physical pixels: at scale < 1 the last view pixel maps short of w-1/h-1.
 * Include letterbox and at least two view pixels, before world/HUD mapping. */
static inline int stronghold_pointer_edges(float x, float y, int w, int h, float sw, float sh)
{
    if (w <= 0 || h <= 0 || sw <= 0 || sh <= 0 || !isfinite(x) || !isfinite(y)) return 0;
    float scale = fminf(sw / w, sh / h), band = fmaxf(2.f, scale);
    float dx = (sw - w * scale) / 2.f, dy = (sh - h * scale) / 2.f;
    float px = x * sw, py = y * sh;
    return (px >= dx + w * scale - band ? 1 : 0) | (px <= dx + band ? 2 : 0) |
           (py >= dy + h * scale - band ? 4 : 0) | (py <= dy + band ? 8 : 0);
}
#endif
