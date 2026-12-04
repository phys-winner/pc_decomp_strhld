#include "../android/host/pointer_edges.h"
#include <assert.h>
#include <stdio.h>

static void check(float scale, int box)
{
    int w = 1600, h = 720;
    float sw = w * scale + (box == 1 ? 80 : 0), sh = h * scale + (box == 2 ? 80 : 0);
    float dx = (sw - w * scale) / 2, dy = (sh - h * scale) / 2;
    float band = fmaxf(2, scale);
    assert(stronghold_pointer_edges(0, .5f, w, h, sw, sh) == 2);
    assert(stronghold_pointer_edges((sw-1)/sw, .5f, w, h, sw, sh) == 1);
    assert(stronghold_pointer_edges(.5f, 0, w, h, sw, sh) == 8);
    assert(stronghold_pointer_edges(.5f, (sh-1)/sh, w, h, sw, sh) == 4);
    assert(stronghold_pointer_edges(0, 0, w, h, sw, sh) == 10);
    assert(stronghold_pointer_edges((sw-1)/sw, (sh-1)/sh, w, h, sw, sh) == 5);
    assert(stronghold_pointer_edges(.5f, .5f, w, h, sw, sh) == 0);
    assert(stronghold_pointer_edges((dx+band+1)/sw, .5f, w, h, sw, sh) == 0);
    assert(stronghold_pointer_edges((sw-dx-band-1)/sw, .5f, w, h, sw, sh) == 0);
    assert(stronghold_pointer_edges(.5f, (dy+band+1)/sh, w, h, sw, sh) == 0);
    assert(stronghold_pointer_edges(.5f, (sh-dy-band-1)/sh, w, h, sw, sh) == 0);
}
int main(void)
{
    const float scales[] = {.5f, .9375f, 1, 2.25f};
    for (unsigned i=0; i<sizeof scales/sizeof *scales; ++i)
        for (int box=0; box<3; ++box) check(scales[i], box);
    assert(!stronghold_pointer_edges(NAN, 0, 1600, 720, 800, 360));
    assert(!stronghold_pointer_edges(0, 0, 0, 720, 800, 360));
    puts("Physical pointer edges: four scales, both letterbox axes, corners and interior PASS");
}
