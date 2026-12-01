#!/usr/bin/env python3
"""Acrescenta ao GLB da boneca clipes de "apontar" separados por lado.

Por que existe
--------------
O GLB traz `apontar_bracos` e `apontar_pernas`, mas os dois mexem nos dois
lados. O app precisa que tocar o braço/perna ESQUERDO anime só o esquerdo, e o
direito só o direito (como a seção "Corpo" do README descreve).

Em vez de girar ossos por código (o que quebrava, porque os ossos deste rig têm
rotação de repouso diferente de zero: braços a +-45 graus e pernas a 180 graus),
este script apenas RECORTA os clipes que o animador já fez:

* `apontar_braco_esq` / `apontar_braco_dir`: `apontar_bracos` tem duas fases em
  sequência (1: braço esquerdo sobe e o direito aponta; 2: o inverso), com a
  pose neutra entre elas. Cada clipe novo é uma das fases.
* `apontar_perna_esq` / `apontar_perna_dir`: `apontar_pernas` é um AGACHAMENTO
  (o quadril desce 6 cm e os dois joelhos dobram, com os pés plantados). Se só
  uma perna se mexesse com o quadril descendo, a outra afundaria no chão. Por
  isso, nos clipes novos o quadril e a perna do outro lado ficam parados e só a
  perna tocada dobra o joelho para a frente (o pé sobe ~6 cm). O tronco e o
  braço que aponta continuam como o animador fez.

Uso (na pasta boneca_digital):   python3 tools/gerar_clipes_laterais.py
Só precisa de numpy. É seguro rodar de novo: se os clipes já existem, não faz nada.
"""
import json
import struct
import sys
from pathlib import Path

import numpy as np

GLB = Path(__file__).resolve().parents[1] / "assets" / "boneca_3d" / "grab3d-lowpoly-character-welcome.glb"

# (nome novo, clipe de origem, (inicio, fim) em segundos, juntas que ficam paradas)
# As janelas incluem ~0,3 s de folga antes/depois do movimento (medido nos dados:
# fase 1 dos braços 0,53-2,37 s; fase 2 2,93-4,63 s; pernas 0,67-3,77 s).
# Congelar o quadril ("hips") nas pernas evita o agachamento; ver docstring.
NOVOS = [
    ("apontar_braco_esq", "apontar_bracos", (0.23, 2.67), ()),
    ("apontar_braco_dir", "apontar_bracos", (2.63, 4.93), ()),
    ("apontar_perna_esq", "apontar_pernas", (0.37, 4.07), ("hips", "upperLeg.R", "lowerLeg.R", "foot.R")),
    ("apontar_perna_dir", "apontar_pernas", (0.37, 4.07), ("hips", "upperLeg.L", "lowerLeg.L", "foot.L")),
]

FLOAT = 5126
NCOMP = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}


def read_glb(path):
    data = path.read_bytes()
    magic, version, _ = struct.unpack("<4sII", data[:12])
    if magic != b"glTF" or version != 2:
        raise SystemExit("Arquivo não é um GLB 2.0.")
    pos, doc, binary = 12, None, b""
    while pos < len(data):
        size, kind = struct.unpack("<I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + size]
        if kind == b"JSON":
            doc = json.loads(chunk)
        elif kind == b"BIN\x00":
            binary = bytearray(chunk)
        pos += 8 + size
    return doc, binary


def write_glb(path, doc, binary):
    js = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    js += b" " * (-len(js) % 4)
    binary = bytes(binary) + b"\x00" * (-len(binary) % 4)
    total = 12 + 8 + len(js) + 8 + len(binary)
    out = struct.pack("<4sII", b"glTF", 2, total)
    out += struct.pack("<I4s", len(js), b"JSON") + js
    out += struct.pack("<I4s", len(binary), b"BIN\x00") + binary
    path.write_bytes(out)


def read_accessor(doc, binary, index):
    acc = doc["accessors"][index]
    view = doc["bufferViews"][acc["bufferView"]]
    count, n = acc["count"], NCOMP[acc["type"]]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    raw = bytes(binary[start:start + count * n * 4])
    return np.frombuffer(raw, dtype=np.float32).reshape(count, n).astype(np.float64)


def add_accessor(doc, binary, array, kind, with_range=False):
    """Acrescenta um accessor float32 (alinhado a 4 bytes) e devolve seu índice."""
    binary.extend(b"\x00" * (-len(binary) % 4))
    raw = np.ascontiguousarray(array, dtype=np.float32).tobytes()
    doc["bufferViews"].append({"buffer": 0, "byteOffset": len(binary), "byteLength": len(raw)})
    binary.extend(raw)
    acc = {"bufferView": len(doc["bufferViews"]) - 1, "componentType": FLOAT,
           "count": int(array.shape[0]), "type": kind}
    if with_range:  # exigido pela especificação para os tempos de animação
        acc["min"] = [float(array.min())]
        acc["max"] = [float(array.max())]
    doc["accessors"].append(acc)
    return len(doc["accessors"]) - 1


def slerp(a, b, u):
    dot = float(np.dot(a, b))
    if dot < 0:
        b, dot = -b, -dot
    if dot > 0.9995:
        r = a + (b - a) * u
        return r / np.linalg.norm(r)
    theta = np.arccos(dot)
    return (np.sin((1 - u) * theta) * a + np.sin(u * theta) * b) / np.sin(theta)


def sample(times, values, rotation, t):
    t = min(max(t, times[0]), times[-1])
    k = min(int(np.searchsorted(times, t, side="right")) - 1, len(times) - 2)
    span = times[k + 1] - times[k]
    u = 0.0 if span == 0 else (t - times[k]) / span
    if rotation:
        return slerp(values[k], values[k + 1], u)
    return values[k] * (1 - u) + values[k + 1] * u


def cut_track(times, values, rotation, t0, t1):
    """Recorta [t0, t1], com chaves nas bordas, recomeçando o tempo em zero."""
    eps = 1e-6
    inner = [k for k, t in enumerate(times) if t0 + eps < t < t1 - eps]
    new_t = [0.0] + [times[k] - t0 for k in inner] + [t1 - t0]
    new_v = [sample(times, values, rotation, t0)] + [values[k] for k in inner] \
        + [sample(times, values, rotation, t1)]
    new_v = np.array(new_v)
    if rotation:  # mantém todos os quaternions no mesmo hemisfério (sem giro longo)
        for k in range(1, len(new_v)):
            if np.dot(new_v[k - 1], new_v[k]) < 0:
                new_v[k] = -new_v[k]
    return np.array(new_t), new_v


def hold_track(times, values, rotation, t0, duration):
    """Trilha constante (osso parado) com o valor da pose em t0."""
    v = sample(times, values, rotation, t0)
    return np.array([0.0, duration]), np.array([v, v])


def build_clip(doc, binary, name, source, window, frozen, cache):
    names = {i: n.get("name") for i, n in enumerate(doc["nodes"])}
    src = next(a for a in doc["animations"] if a["name"] == source)
    t0, t1 = window
    duration = t1 - t0
    channels, samplers = [], []
    for ch in src["channels"]:
        sam = src["samplers"][ch["sampler"]]
        path = ch["target"]["path"]
        rotation = path == "rotation"
        joint = names[ch["target"]["node"]]
        times = read_accessor(doc, binary, sam["input"]).ravel()
        values = read_accessor(doc, binary, sam["output"])
        constant = bool(np.abs(values - values[0]).max() < 1e-9)
        if joint in frozen or constant:
            new_t, new_v = hold_track(times, values, rotation, t0, duration)
        else:
            new_t, new_v = cut_track(times, values, rotation, t0, t1)
        # Os tempos são compartilhados entre juntas; evita duplicar accessors.
        key = (tuple(np.round(new_t, 6)))
        if key not in cache:
            cache[key] = add_accessor(doc, binary, new_t.reshape(-1, 1), "SCALAR", with_range=True)
        out = add_accessor(doc, binary, new_v, "VEC4" if rotation else "VEC3")
        samplers.append({"input": cache[key], "output": out, "interpolation": "LINEAR"})
        channels.append({"sampler": len(samplers) - 1, "target": dict(ch["target"])})
    doc["animations"].append({"name": name, "samplers": samplers, "channels": channels})


def main():
    doc, binary = read_glb(GLB)
    existing = {a["name"] for a in doc["animations"]}
    if any(n[0] in existing for n in NOVOS):
        print("Os clipes laterais já existem no GLB. Nada a fazer.")
        return 0
    for _, source, _, _ in NOVOS:
        if source not in existing:
            raise SystemExit(f"Clipe de origem ausente no GLB: {source}")
    # Descarta qualquer preenchimento além do tamanho declarado do buffer.
    del binary[doc["buffers"][0]["byteLength"]:]
    cache = {}
    for name, source, window, frozen in NOVOS:
        build_clip(doc, binary, name, source, window, frozen, cache)
        print(f"+ {name}  ({window[1] - window[0]:.2f} s, a partir de {source})")
    doc["buffers"][0]["byteLength"] = len(binary)
    write_glb(GLB, doc, binary)
    print(f"GLB atualizado: {GLB}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
