"""Caso de prueba para la recalibración en la aplicación (VehicleCalibrator).

Toma dos tramos de sesiones sanas de validación de carOBD y calcula con numpy la media, la desviación, el error de referencia y el umbral recalibrados usando un
reconstructor determinista (salida = 0.5 × entrada), para comparar con el cálculo en Dart.
"""
import json
import os
import sys

import numpy as np

import comun as C

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(C.RES, 'calibration_case.json')
ses, modo = C.load_carobd()
tr, va, te = C.split_sesiones(modo)
tramos = [ses[va[0]][:400].astype(np.float64).round(4), ses[va[1]][:300].astype(np.float64).round(4)]
x = np.concatenate(tramos)
me, es = x.mean(0), x.std(0) + 1e-6
E = []
for t in tramos:
    z = ((t - me) / es).astype(np.float32)
    for stop in range(C.W, len(t) + 1, C.STEP):
        win = z[stop - C.W:stop]
        E.append(((win - 0.5 * win) ** 2).mean(0))
E = np.array(E, dtype=np.float64)
eb = np.percentile(E, 99, axis=0)
th = float(np.percentile((E / eb).max(1), 99))
json.dump(dict(senales=C.PIDS, sesiones=[t.tolist() for t in tramos], ventanas=len(E),
               media=me.tolist(), escala=es.tolist(), error_referencia=eb.tolist(), umbral=th),
          open(OUT, 'w'))
print(OUT, len(E), th)
