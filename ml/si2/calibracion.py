"""E10. Recalibracion por vehiculo: efecto de las diferencias entre vehiculos sobre las falsas alarmas.

Para cada vehiculo de la flota de Barreto se estima cuanto se desplazan (mediana) y se dispersan (rango
intercuartilico) sus senales respecto del Toyota Etios de carOBD. Ese desplazamiento se aplica a las sesiones
de carOBD para obtener un "vehiculo equivalente" y se compara el detector desplegado tal cual (normalizacion,
error de referencia y umbral del Etios) con el mismo modelo recalibrado con 0.5, 1, 3 o 5 horas de operacion sana
(sin reentrenar la red). Uso: python calibracion.py  (SOLO_A=1 ejecuta solo la parte sin recalibrar).
"""
import json
import os

import numpy as np
import pandas as pd
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'
import tensorflow as tf  # noqa: E402

import comun as C  # noqa: E402

CFG = json.load(open(os.path.join(C.MOD, 'vera_config.json')))
it = tf.lite.Interpreter(model_path=os.path.join(C.MOD, 'vera_ae_conv.tflite'), num_threads=1)
it.resize_tensor_input(it.get_input_details()[0]['index'], [256, C.W, len(C.PIDS)])
it.allocate_tensors()
I, O = it.get_input_details()[0]['index'], it.get_output_details()[0]['index']


def errores(X):
    """Error cuadratico medio por senal de cada ventana (X ya normalizada)."""
    out = []
    for i in range(0, len(X), 256):
        b = X[i:i + 256]
        n = len(b)
        if n < 256:
            b = np.concatenate([b, np.zeros((256 - n,) + b.shape[1:], np.float32)])
        it.set_tensor(I, b.astype(np.float32))
        it.invoke()
        out.append(((b - it.get_tensor(O)) ** 2).mean(1)[:n])
    return np.concatenate(out)


# ---------------------------------------------------------------- desplazamiento entre vehiculos (Barreto)
# El avance de encendido se excluye: en el archivo de Barreto su escala no coincide con la del estandar (mediana ~50 grados mayor), y el ajuste de
# combustible de corto plazo tiene valores incompatibles en algunos vehiculos (hasta -74%).
MAPA = {'COOLANT_TEMPERATURE': 'ENGINE_COOLANT_TEMP', 'INTAKE_AIR_TEMP': 'AIR_INTAKE_TEMP',
        'INTAKE_MANIFOLD_PRESSURE': 'INTAKE_MANIFOLD_PRESSURE', 'ENGINE_LOAD': 'ENGINE_LOAD',
        'THROTTLE': 'THROTTLE_POS'}
b = pd.read_csv(os.path.join(C.DATA, 'OBDdatasets', 'masterDegreeResearch', 'dailyRoutes.csv'), sep=';', low_memory=False)
b = b[b.VEHICLE_ID.notna()]
n = b.VEHICLE_ID.value_counts()
b = b[b.VEHICLE_ID.isin(n[n >= 100].index)].copy()
for c in set(MAPA.values()) | {'ENGINE_RPM'}:
    b[c] = pd.to_numeric(b[c].astype(str).str.replace('%', '').str.replace(',', '.'), errors='coerce')
b = b[b.ENGINE_RPM > 0]  # solo motor encendido, como en carOBD
ses, modo = C.load_carobd()
tr, va, te = C.split_sesiones(modo)
ref = np.concatenate([ses[k] for k in ses])
ref = ref[ref[:, C.IX['ENGINE_RPM']] > 0]
iqr = lambda v: np.subtract(*np.nanpercentile(v, [75, 25]))
transf = {}
for v, g in b.groupby('VEHICLE_ID'):
    t = {}
    for p, col in MAPA.items():
        x = g[col].dropna()
        if len(x) < 50 or iqr(x) == 0:
            continue
        r = ref[:, C.IX[p]]
        t[p] = (float(np.median(x)), float(np.median(r)), float(np.clip(iqr(x) / iqr(r), 0.5, 2.0)))
    transf[v] = t


def aplicar(x, t):
    y = x.copy()
    for p, (mv, mr, k) in t.items():
        j = C.IX[p]
        y[:, j] = mv + (x[:, j] - mr) * k
    return y


# ---------------------------------------------------------------- evaluacion
def ventanas_sesion(x, media, escala):
    return C.ventanas(((x - media) / escala).astype(np.float32))[0]


def alerta(sobre, m):
    return np.convolve(sobre.astype(int), np.ones(m, dtype=int), mode='full')[:len(sobre)] >= m


def episodios(al):
    return int(np.sum(al[1:] & ~al[:-1]) + al[0]) if len(al) else 0


M = CFG['persistencia'] if 'persistencia' in CFG else 3
media0, escala0 = np.array(CFG['media']), np.array(CFG['escala'])
ebar0, thr0 = np.array(CFG['error_referencia']), float(CFG['umbral'])

# ---------------------------------------------------------------- parte A: detector sin recalibrar en cada vehiculo
filas = []
for v, t in sorted(transf.items(), key=lambda kv: int(kv[0].replace('car', ''))):
    al, n, ep, seg = 0, 0, 0, 0
    for k in te:
        x = aplicar(ses[k], t)
        s = (errores(ventanas_sesion(x, media0, escala0)) / ebar0).max(1)
        a_ = alerta(s > thr0, M)
        al += a_.sum(); n += len(a_); ep += episodios(a_); seg += len(x)
    fila = dict(vehiculo=v, senales_desplazadas=len(t), pct_tiempo_en_alerta=al / n, fa_hora=ep / (seg / 3600),
                **{'desp_' + p: round(mv - mr, 2) for p, (mv, mr, k) in t.items()})
    filas.append(fila)
    print(fila, flush=True)
A = pd.DataFrame(filas)
A.to_csv(os.path.join(C.RES, 'e10_sin_recalibrar.csv'), index=False)
if os.environ.get('SOLO_A'):
    print(A.round(3).to_string()); raise SystemExit

# ---------------------------------------------------------------- parte B: horas de operacion sana para recalibrar
# Como el desplazamiento es lineal por senal, la estandarizacion recalibrada lo absorbe; lo que cambia es cuantas
# horas sanas se usan para estimar media, desviacion, error de referencia y umbral. Se usan las sesiones de
# validacion en orden aleatorio (5 repeticiones) y se evalua en las sesiones de prueba (sanas y con falla).
series_te = C.series_con_falla(ses, te, 11)
filas = []
for horas in (0.5, 1, 3, 5, 11.6):
    for rep in range(5 if horas < 11 else 1):
        orden = np.random.default_rng(rep).permutation(va)
        cal, acum = [], 0
        for k in orden:
            cal.append(ses[k]); acum += len(ses[k])
            if acum >= horas * 3600:
                break
        calx = np.concatenate(cal)
        me, es = calx.mean(0), calx.std(0) + 1e-6
        E1 = np.concatenate([errores(ventanas_sesion(x, me, es)) for x in cal if len(x) >= C.W])
        eb = np.percentile(E1, 99, axis=0)
        th = float(np.percentile((E1 / eb).max(1), 99))
        ep, seg = 0, 0
        for k in te:
            s = (errores(ventanas_sesion(ses[k], me, es)) / eb).max(1)
            ep += episodios(alerta(s > th, M)); seg += len(ses[k])
        det = []
        for s_ in series_te:
            X, ends = C.ventanas(((s_['x'] - me) / es).astype(np.float32))
            sc = (errores(X) / eb).max(1)
            sol = np.minimum(ends, s_['fin']) - np.maximum(ends - C.W, s_['ini'])
            det.append(bool((alerta(sc > th, M) & (sol >= C.W // 2)).any()))
        f = dict(horas=horas, rep=rep, horas_usadas=acum / 3600, fa_hora=ep / (seg / 3600), det=float(np.mean(det)))
        filas.append(f)
        print(f, flush=True)
Bt = pd.DataFrame(filas)
Bt.to_csv(os.path.join(C.RES, 'e10_horas_calibracion.csv'), index=False)
G = Bt.groupby('horas')[['fa_hora', 'det']].agg(['mean', 'std'])
C.guardar_json(dict(vehiculos=len(A), pct_alerta_mediana=float(A.pct_tiempo_en_alerta.median()),
                    pct_alerta_min=float(A.pct_tiempo_en_alerta.min()), fa_sin_mediana=float(A.fa_hora.median()),
                    por_horas={str(h): dict(fa_media=float(G.loc[h, ('fa_hora', 'mean')]), fa_de=float(G.loc[h, ('fa_hora', 'std')]),
                                            det_media=float(G.loc[h, ('det', 'mean')]), det_de=float(G.loc[h, ('det', 'std')]))
                               for h in G.index},
                    transformaciones=transf), 'e10_resumen.json')
print(A.round(3).to_string()); print(G.round(3).to_string())
