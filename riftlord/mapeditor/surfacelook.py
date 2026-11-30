"""The surface weathering as the viewport draws it: what each master material does with
MPC_Enviro_Level's values (riftlord/build/world/surfaces.py), each material's own numbers
for it, and the vertex paint of each placement that carries some.

Read from the masters' base-pass pixel shaders (Master_Structure sh061, Master_Prop sh086,
Master_Terrain_Rock sh003, Master_SnowTrees sh002, Master_Snow_Mountains sh000,
M_Ice_Formations sh005; FLocalVF, the same blend in every vertex factory). N is the world
normal, n the geometric normal's z, (R, G, B, A) the vertex colour (the placement's paint,
else the mesh's own vertex colours, else white), g the material's MRA green:

* up, kind 'steep': |N.z| * min(3 * max(n, 0), 1);
  kind 'blend': |N.z| * saturate(n ^ Blend * Contrast), 0 when n <= 0.
* snow mask = Snow * SnowOverride * (R * up + min((g * c) ^ SnowVertexMaskTex_Power, 1)),
  c = 1 - B; colour lerps toward Snow_BC * ColorSnow (rock, props, walls) or
  Snow_BC * SnowTint (snow trees, mountains, ice formations).
* sand mask = Sand * SandOverride * saturate(R * up + min((g * c) ^ SandVertexMaskTex_Power, 1)),
  c = 1 - B on walls and rock, c = B on props; colour toward Sand_BC * ColorSand (walls,
  props) or Sand_BC * SandTint (rock).
* ice: colour toward IceTint by Ice * (1 - G), and glow (emissive) toward
  lerp(EM_OuterColor, luminance(BC_Ice, refracted) * EM_InnerColor * Emissive Intensity Ice,
  r.z ^ IceFresnel) by the same mask, less the snow and sand masks over it (r the view
  reflected about the ice normal, tangent space; the viewport takes N . view).
* moss on rock: saturate((N.z + 1) / 2 * (MossWorldBlendMax - MossBlendFalloff)
  + MossBlendFalloff) * A * MossLayerOpacity * MossRock; on walls and props: the baked
  ambient occlusion squared * PrecomputedAOMask * MossCastle * (1 - Moss_WorldOverlay_MK).
  Colour Moss_BC * Moss_Color * (1 + (1 - v) ^ MossFuzzyPower * MossFuzzyBright
  - v * MossFuzzyDark), v = saturate(N . view).
* walls only, before BC_FinalBrightness: lerp toward luminance (0.3, 0.59, 0.11) by
  DesaturateCastleStone, then an overlay blend with ColorStoneCastle.

Rain changes roughness and drips only. The viewport draws a texture with flat lighting, so
it uses the geometric normal for N, the texture means below for textures sampled in world
space, the mean of g ^ power for the all-over term (exact for a placement painted one
colour), the mean of each placement's paint, and no baked occlusion (1).
"""

import functools

#: What each master's blend takes: per layer, its up kind and parameters, its all-over
#: channel ('1-b', 'b' or None) and exponent parameter, its texture parameter and its
#: tint (an MPC value by name, or ('param', name) for the material's own).
FAMILIES = {
    'Master_Structure': {
        'snow': {'up': ('steep',), 'all': ('1-b', 'SnowVertexMaskTex_Power'),
                 'tex': 'Snow_BC', 'tint': 'ColorSnow', 'clamp': False},
        'sand': {'up': ('blend', 'SandBlend', 'SandContrast'),
                 'all': ('1-b', 'SandVertexMaskTex_Power'),
                 'tex': 'Sand_BC', 'tint': 'ColorSand', 'mpc': 'UseSandCastle'},
        'ice': True, 'moss': 'castle', 'stone': True},
    'Master_Prop': {
        'snow': {'up': ('steep',), 'all': ('1-b', 'SnowVertexMaskTex_Power'),
                 'tex': 'Snow_BC', 'tint': 'ColorSnow', 'clamp': False},
        'sand': {'up': ('steep',), 'all': ('b', 'SandVertexMaskTex_Power'),
                 'tex': 'Sand_BC', 'tint': 'ColorSand', 'mpc': 'UseSandCastle'},
        'ice': True, 'moss': 'castle'},
    'Master_Terrain_Rock': {
        'snow': {'up': ('steep',), 'all': ('1-b', 'SnowVertexMaskTex_Power'),
                 'tex': 'Snow_BC', 'tint': 'ColorSnow', 'clamp': False},
        'sand': {'up': ('steep',), 'all': ('1-b', 'SandVertexMaskTex_Power'),
                 'tex': 'Sand_BC', 'tint': ('param', 'SandTint'), 'mpc': 'UseSandRock'},
        'ice': True, 'moss': 'rock'},
    'Master_SnowTrees': {
        'snow': {'up': ('blend', 'SnowBlend', 'SnowContrast'), 'all': None,
                 'tex': 'Snow_BC', 'tint': ('param', 'SnowTint'), 'clamp': True}},
    'Master_Snow_Mountains': {
        'snow': {'up': ('blend', 'SnowBlend', 'SnowContrast'), 'all': None,
                 'tex': 'Snow_BC', 'tint': ('param', 'SnowTint'), 'clamp': True}},
    'M_Ice_Formations': {
        'snow': {'up': ('steep',), 'all': ('1-b', 'SnowVertexMaskTex_Power'),
                 'tex': 'Snow_BC', 'tint': ('param', 'SnowTint'), 'clamp': True}},
}
#: Size, in pixels, the textures are measured at.
MEASURE_SIZE = 256

#: What each master does with a placement's vertex paint, by channel: [(effect, end)],
#: `end` 1 when the channel at 1 gives the effect in full, 0 when at 0. '{X}' is the
#: texture of the material's texture parameter X. Read from the base-pass pixel shaders
#: (the COLOR0 interpolant's read mask, then the blend it feeds); vertex shaders only pass
#: the colour on (Master_Foliage's shadow pass too, for the same leaf mask). Census of all
#: 385 shipped masters, 2026-11-25: these 12 are the ones on level placements that read it;
#: UNDECODED the others that read some; every other master reads none.
PAINT = {
    'Master_Structure': {'r': [('Snow and sand on top', 1)], 'g': [('Ice', 0)],
                         'b': [('Snow and sand all over', 0)],
                         #: lit-by-lightmap permutations only: the moss normal's blend
                         'a': [('Moss relief', 1)]},
    'Master_Prop': {'r': [('Snow and sand on top', 1)], 'g': [('Ice', 0)],
                    'b': [('Snow all over', 0), ('Sand all over', 1)]},
    'Master_Terrain_Rock': {'r': [('Snow and sand on top', 1)], 'g': [('Ice', 0)],
                            'b': [('Snow and sand all over', 0)], 'a': [('Moss', 1)]},
    'M_Ice_Formations': {'r': [('Snow on top', 1)], 'b': [('Snow all over', 0)]},
    'Master_Snow_Mountains': {'r': [('Snow on top', 1)]},
    #: BC_1, then toward BC_2 by R, BC_3 by G, BC_4 by B, back to BC_1 by A (MRH, NM alike)
    'Master_Enviro_MeshPaint_Shell': {'r': [('{BC_1}', 0), ('{BC_2}', 1)], 'g': [('{BC_3}', 1)],
                                      'b': [('{BC_4}', 1)], 'a': [('{BC_1}', 1)]},
    'Master_Enviro_MeshPaint_Terrain': {'r': [('{BC_1}', 0), ('{BC_2}', 1)],
                                        'g': [('{BC_3}', 1)], 'b': [('{BC_4}', 1)],
                                        'a': [('{BC_1}', 1)]},
    #: EM_1 at EM_1_Strength by B (else EM_1 ^ 10 * EM_3_Brightness), then toward EM_2 by
    #: G, then toward the EM_3 glow by R; B also blends the two normal samples
    'Master_Lava': {'r': [('EM_3 glow', 1)], 'g': [('EM_2 glow', 1)],
                    'b': [('EM_3 glow', 0), ('EM_1 glow', 1)]},
    #: foam added to the water: BC_Far * WhiteCapWave1 by R, toward BC_Near by G, toward
    #: BC_Blue by B
    'Master_Water_Waterfall': {'r': [('BC_Far foam', 1)],
                               'g': [('BC_Far foam', 0), ('BC_Near foam', 1)],
                               'b': [('BC_Blue', 1)]},
    #: the dithered opacity mask: at 0 no leaf draws
    'Master_Foliage': {'a': [('Leaves', 1)]},
    'M_organic_master': {'r': [('{Red detail color texture}', 0), ('{Global Color Texture}', 1)],
                         'g': [('{Green detail color texture}', 0)],
                         'b': [('{Blue detail color texture}', 0)]},
    'M_island_mesh_master': {'b': [('{Blue detail color texture}', 0)]},
}
#: Masters that read vertex colour for uses not worked out (none on a level placement):
#: the channels each reads. UI, particle, character and grass masters.
UNDECODED = {
    'BG_Additive': 'rgba',
    'Foliage_MasterMaterial': 'a',
    'MAT_Bonus_Skull': 'rgba',
    'MAT_FX_CountdownRing_Gradient': 'rgba',
    'MAT_FX_CountdownRing_Particles': 'rgba',
    'MAT_FX_ParchmentInitial': 'rgba',
    'MAT_FX_ParchmentSmoke': 'rgba',
    'MAT_FX_Parchment_Sparks': 'rgba',
    'MAT_FX_SkellyTest': 'rgb',
    'MAT_FX_SwirlTail': 'a',
    'MAT_UI_BonusSkulls_Glow': 'rgba',
    'MAT_UI_BonusSkulls_Overlay': 'rgba',
    'MAT_UI_SpellbookDetailsBG': 'rgba',
    'MTL_BF_Foliage_MASTER': 'b',
    'M_BeechForestLOD3': 'a',
    'M_Butterfly': 'rgb',
    'M_DistortionSwipes': 'r',
    'M_FireSkinShaderOpaque': 'b',
    'M_FireflyGlow': 'rgba',
    'M_Gatling_Flare': 'rgb',
    'M_LightningFast': 'rg',
    'M_MagicBolt_FXMat': 'rgb',
    'M_Master_FX_Blend': 'rgba',
    'M_Shine': 'r',
    'M_SolidOpaqueUnlit': 'rgb',
    'M_Sparrow_Primary_Flare': 'rgb',
    'M_SplineFX': 'a',
    'M_SplineFX_Panner': 'a',
    'M_TrapSummonMacroUVLight': 'rgba',
    'M_VorwickEnergySkin': 'b',
    'MasterFX_MeshSwipes': 'r',
    'MasterXprojectile': 'rgb',
    'Master_Character': 'r',
    'Master_Enviro_MeshPaint_EnviroGeo': 'a',
    'Mfx_FireWall': 'r',
    'MinimapBlip_MAT': 'rgba',
    'NewMaterial': 'rgba',
    'PomMaterial': 'rgb',
    'Proto_Master_Vapor_Frost': 'rgba',
    'SpellbookGlow': 'rgba',
    'StadiaMediaPlayer_Video_Material': 'rgba',
    'Test': 'rgba',
    'TornadoTEST': 'a',
    'UI_Arrow_Neutral': 'rgba',
    'UI_Background_On': 'rgba',
    'UI_Book_Hover': 'rgba',
    'UI_Book_Neutral': 'rgba',
    'UI_Cloud1': 'rgba',
    'UI_Cloud2': 'rgba',
    'UI_Cloud3': 'rgba',
    'UI_Flag': 'rgba',
    'UI_Heroes_Hovered': 'rgba',
    'UI_Heroes_Neutral': 'rgba',
    'UI_MAT_ProgressBar': 'rgba',
    'UI_Parchment_Neutral': 'rgba',
    'UI_Parchment_On': 'rgba',
    'UI_Parchment_Wavy': 'rgba',
    'UI_Shield': 'rgba',
    'UI_Skull': 'rgba',
    'UI_Traps_Hover': 'rgba',
    'UI_Traps_Neutral': 'rgba',
    'UI_Trinket_Hovered': 'rgba',
    'UI_Trinket_Neutral': 'rgba',
    'UI_Upgrade_BG_Active': 'rgba',
    'UI_Weapons_Hover': 'rgba',
    'UI_Weapons_Neutral': 'rgba',
    'WindBelt': 'r',
    'bese_material': 'rgb',
    'test': 'rgba',
    'Master_CharacterFXShell': 'rgba',
    'Master_Character_Cloaked': 'rgba',
    'Master_Character_Optimized': 'rgba',
    'M_ZW_grass_master': 'rgba',
    'Wisp': 'rgba',
}


def _chain(path):
    """(family name, {scalar}, {vector}, {texture: path}) along a material's parents, the
    nearest value winning, or None when the chain ends at no master in FAMILIES."""
    got = _walk(path)
    return got if got and got[0] in FAMILIES else None


@functools.lru_cache(maxsize=2048)
def _walk(path):
    """(master name, {scalar}, {vector}, {texture: path}) along a material's parents, the
    nearest value winning, or None when the chain does not read."""
    from riftlord.formats.omd3 import omd3matlook
    scalars, vectors, textures = {}, {}, {}
    cur = path
    for _ in range(omd3matlook.MAX_PARENTS):
        if not cur:
            return None
        try:
            names, pkg, props = omd3matlook._export_props(cur, numbered=True)
        except Exception:                            # noqa: BLE001
            return None
        for v in props.get('ScalarParameterValues') or []:
            n = (v.get('ParameterInfo') or {}).get('Name') if isinstance(v, dict) else None
            if n:
                scalars.setdefault(n, v.get('ParameterValue'))
        for v in props.get('VectorParameterValues') or []:
            n = (v.get('ParameterInfo') or {}).get('Name') if isinstance(v, dict) else None
            if n:
                vectors.setdefault(n, v.get('ParameterValue'))
        for v in props.get('TextureParameterValues') or []:
            n = (v.get('ParameterInfo') or {}).get('Name') if isinstance(v, dict) else None
            if n and n not in textures:
                textures[n] = omd3matlook._parent_path(pkg, names, v.get('ParameterValue'))
        if 'CachedExpressionData' in props:
            leaf = cur.rsplit('/', 1)[-1]
            for n, v in omd3matlook._defaults(props).items():
                (vectors if isinstance(v, list) else scalars).setdefault(n, v)
            params = (props['CachedExpressionData'].get('Parameters') or {})
            entries = params.get('RuntimeEntries') or {}
            infos = (entries[2].get('ParameterInfos') or []) if len(entries) > 2 else []
            for info, ref in zip(infos, params.get('TextureValues') or []):
                n = info.get('Name') if isinstance(info, dict) else None
                if n and n not in textures:
                    textures[n] = omd3matlook._parent_path(pkg, names, ref)
            return leaf, scalars, vectors, textures
        cur = omd3matlook._parent_path(pkg, names, props.get('Parent'))
    return None


@functools.lru_cache(maxsize=256)
def _pixels(texture):
    """float (h, w, 3) of a texture's top mip at MEASURE_SIZE, values 0..1, or None."""
    if not texture:
        return None
    try:
        import io
        import numpy as np
        from PIL import Image
        from riftlord.mapeditor import omd3serve
        png = omd3serve.texture_png(texture, size=MEASURE_SIZE)
        if not png:
            return None
        return np.asarray(Image.open(io.BytesIO(png)).convert('RGB'), np.float64) / 255.0
    except Exception:                                # noqa: BLE001
        return None


def _mean_linear(texture):
    """[r, g, b] mean of a base-colour (sRGB) texture in linear light, or None."""
    px = _pixels(texture)
    if px is None:
        return None
    import numpy as np
    lin = np.where(px <= 0.04045, px / 12.92, ((px + 0.055) / 1.055) ** 2.4)
    return [round(float(c), 4) for c in lin.reshape(-1, 3).mean(axis=0)]


def _mean_green_pow(texture, power):
    """Mean of (MRA green) ^ power, or None."""
    px = _pixels(texture)
    if px is None or power is None:
        return None
    return round(float((px[..., 1] ** float(power)).mean()), 4)


def _rgb(v, default=(1.0, 1.0, 1.0)):
    return [float(x) for x in v[:3]] if isinstance(v, list) and len(v) >= 3 else list(default)


def _mul(a, b):
    return [round(x * y, 4) for x, y in zip(a, b)]


@functools.lru_cache(maxsize=2048)
def describe(material):
    """What the viewport needs to draw one material's weathering (module docstring), or
    None when its master reads none of MPC_Enviro_Level's values."""
    path = _path(material)
    got = _chain(path) if path else None
    if not got:
        return None
    family, sc, vec, tex = got
    spec = FAMILIES[family]
    mra = tex.get('MRA')
    out = {'family': family}
    for layer in ('snow', 'sand'):
        s = spec.get(layer)
        if not s:
            continue
        over = 'SnowOverride' if layer == 'snow' else 'SandOverride'
        up = s['up']
        d = {'over': float(sc.get(over, 1.0)), 'up': up[0],
             'blend': float(sc.get(up[1], 1.0)) if up[0] == 'blend' else 0.0,
             'contrast': float(sc.get(up[2], 1.0)) if up[0] == 'blend' else 0.0,
             'clamp': bool(s.get('clamp', True))}
        if s['all']:
            power = sc.get(s['all'][1])
            d['all'] = s['all'][0]
            d['power'] = float(power) if power is not None else 1.0
            d['allMean'] = _mean_green_pow(mra, d['power']) or 0.0
        colour = _mean_linear(tex.get(s['tex'])) or [1.0, 1.0, 1.0]
        tint = s['tint']
        if isinstance(tint, tuple):
            d['colour'] = _mul(colour, _rgb(vec.get(tint[1])))
            d['mpcColour'] = None
        else:
            d['colour'] = colour
            d['mpcColour'] = tint
        d['mpc'] = s.get('mpc', 'UseSnowCastle' if layer == 'snow' else None)
        out[layer] = d
    if spec.get('ice'):
        ice = _mean_linear(tex.get('BC_Ice'))
        out['ice'] = {'tint': _rgb(vec.get('IceTint'), (0.0, 0.0, 0.0)),
                      'inner': _mul(_rgb(vec.get('EM_InnerColor'), (0.0, 0.0, 0.0)),
                                    [float(sc.get('Emissive Intensity Ice', 0.0))] * 3),
                      'outer': _rgb(vec.get('EM_OuterColor'), (0.0, 0.0, 0.0)),
                      'fresnel': float(sc.get('IceFresnel', 1.0)),
                      'luminance': round(0.3 * ice[0] + 0.59 * ice[1] + 0.11 * ice[2], 4)
                      if ice else 0.0}
    moss = spec.get('moss')
    if moss:
        m = {'kind': moss,
             'colour': _mul(_mean_linear(tex.get('Moss_BC')) or [1.0, 1.0, 1.0],
                            _rgb(vec.get('Moss_Color'))),
             'fuzzPower': float(sc.get('MossFuzzyPower', 1.0)),
             'fuzzBright': float(sc.get('MossFuzzyBright', 0.0)),
             'fuzzDark': float(sc.get('MossFuzzyDark', 0.0))}
        if moss == 'rock':
            m['falloff'] = float(sc.get('MossBlendFalloff', 0.0))
            m['max'] = float(sc.get('MossWorldBlendMax', 1.0))
            m['opacity'] = float(sc.get('MossLayerOpacity', 1.0))
        else:
            overlay = _pixels(tex.get('Moss_WorldOverlay_MK'))
            # the shader reads the mask's green (swizzle .yzwx into w)
            mean = float(overlay[..., 1].mean()) if overlay is not None else 0.0
            m['scale'] = round(float(sc.get('PrecomputedAOMask', 1.0)) * (1.0 - mean), 4)
        out['moss'] = m
    if spec.get('stone'):
        out['stone'] = {'finalBrightness': _rgb(vec.get('BC_FinalBrightness'))}
    return out


def _path(material):
    """`/Game/...` of a material named by path or bare name, or None."""
    if not material:
        return None
    if str(material).startswith('/Game/'):
        return str(material)
    from riftlord.formats.omd3 import omd3actors
    found = omd3actors._asset_for(material)
    return '/Game/' + found.split('OMD/Content/')[-1] if found else None


def materials(names):
    """{material: description} of every one of `names` that weathers."""
    out = {}
    for n in names or []:
        try:
            d = describe(str(n))
        except Exception:                            # noqa: BLE001
            d = None
        if d:
            out[str(n)] = d
    return out


@functools.lru_cache(maxsize=2048)
def channels(material):
    """What a material does with each vertex paint channel: {'r'|'g'|'b'|'a': {'low':
    [effect], 'high': [effect]}} for the channels it reads (PAINT; an UNDECODED master's
    channels with no effects), {} when it reads none, None when its master is unknown."""
    path = _path(material)
    got = _walk(path) if path else None
    if not got:
        return None
    master, _sc, _vec, tex = got
    if master in UNDECODED:
        return {k: {'low': [], 'high': []} for k in UNDECODED[master]}
    out = {}
    for k, effects in PAINT.get(master, {}).items():
        ends = {'low': [], 'high': []}
        for text, end in effects:
            if text.startswith('{'):
                param = text[1:-1]
                ref = tex.get(param)
                text = ref.rsplit('/', 1)[-1].split('.')[0] if ref else param
            side = ends['high' if end else 'low']
            if text not in side:
                side.append(text)
        out[k] = ends
    return out


def paint_channels(names):
    """{material: channels(material)} of `names`, None for an unknown master."""
    out = {}
    for n in names or []:
        try:
            out[str(n)] = channels(str(n))
        except Exception:                            # noqa: BLE001
            out[str(n)] = None
    return out


def mesh_paint(names):
    """{mesh: [r, g, b, a]} mean of the meshes' own vertex colours, for those carrying
    some (an added mesh draws with them)."""
    from riftlord.build.world import vertexpaint
    out = {}
    for n in names or []:
        try:
            mean = vertexpaint.mesh_mean(str(n))
        except Exception:                            # noqa: BLE001
            mean = None
        if mean:
            out[str(n)] = mean
    return out


@functools.lru_cache(maxsize=8)
def paint(level_name):
    """{piece id: [r, g, b, a] 0..1}: the mean vertex colour of each level placement that
    has some: its own paint (StaticMeshComponent OverrideVertexColors, LOD 0), else its
    mesh's own colours."""
    from riftlord.formats.omd3 import omd3level
    from riftlord.mapeditor import leveldata
    from riftlord.terrainkit import sources
    level = leveldata.level(level_name)
    if level.get('scratch'):
        return {}
    pkgs = omd3level.sublevels(level_name) + omd3level.extra_sublevels(level_name)
    by_sub = {}
    for i, pkg in enumerate(pkgs):
        leaf = pkg.rsplit('/', 1)[-1]
        by_sub['persistent' if i == 0 else leaf[len(level_name) + 1:] if
               leaf.startswith(level_name + '_') else leaf] = pkg
    loaded = {}
    out = {}
    for p in level['pieces']:
        if p.get('source') not in ('component', 'blueprint'):
            continue
        comp = p.get('component') or (p.get('export') if p.get('source') == 'component' else None)
        pkg = by_sub.get(p.get('sub'))
        if not comp or not pkg:
            continue
        if pkg not in loaded:
            try:
                loaded[pkg] = omd3level._load(pkg)
            except (Exception, SystemExit):          # noqa: BLE001
                loaded[pkg] = None
        got = loaded[pkg]
        if not got:
            continue
        info, uexp, hdr = got
        if not 0 < comp <= len(info['exports']):
            continue
        cls = str(info['exports'][comp - 1].get('class') or info['exports'][comp - 1].get('cls') or '')
        if 'StaticMeshComponent' not in cls:
            continue
        try:
            a, b = sources._tail(info, uexp, hdr, comp - 1)
            col = sources.override_colours(uexp, a, b)
        except Exception:                            # noqa: BLE001
            col = None
        if col is not None and len(col):
            out[str(p['id'])] = [round(float(c) / 255.0, 4) for c in col.mean(axis=0)]
    from riftlord.build.world import vertexpaint
    for p in level['pieces']:
        if p.get('mesh') and not p.get('foliage') and str(p['id']) not in out:
            mean = vertexpaint.mesh_mean(p['mesh'])
            if mean:
                out[str(p['id'])] = mean
    return out
