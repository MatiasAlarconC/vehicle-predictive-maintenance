"""E9. Robustez del detector: variabilidad entre semillas y longitud de la ventana.

Uso: python robustez.py <conv|ocsvm> <W> <semilla> [hilos]
Entrena el detector sobre las sesiones sanas de entrenamiento de carOBD con ventanas de W segundos
y lo evalua con el mismo protocolo del experimento E5 (umbral y persistencia fijados en validacion).
"""
import json
import os
import sys
import time

import numpy as np

TIPO, W, SEM = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
HILOS = int(sys.argv[4]) if len(sys.argv) > 4 else 2
os.environ['OMP_NUM_THREADS'] = str(HILOS)
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'
import comun as C  # noqa: E402

C.W = W
from sklearn.metrics import average_precision_score, roc_auc_score  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

ses, modo = C.load_carobd()
tr, va, te = C.split_sesiones(modo)
sc = StandardScaler().fit(np.concatenate([ses[n] for n in tr]))
esc = lambda x: ((x - sc.mean_) / sc.scale_).astype(np.float32)


def sanas(nombres):
    X, sid = [], []
    for i, n in enumerate(nombres):
        w, _ = C.ventanas(esc(ses[n]))
        X.append(w); sid.append(np.full(len(w), i))
    return np.concatenate(X), np.concatenate(sid)


def con_falla(nombres, semilla):
    series = C.series_con_falla(ses, nombres, semilla)
    X, meta = [], []
    for j, s in enumerate(series):
        T = len(s['x'])
        ends = np.arange(W, T + 1, C.STEP)
        solape = np.minimum(ends, s['fin']) - np.maximum(ends - W, s['ini'])
        idx = np.where(solape > 0)[0]
        xs = esc(s['x'])
        X.append(np.stack([xs[e - W:e] for e in ends[idx]]))
        meta += [(j, nombres.index(s['sesion']), i, solape[i], list(C.ESCENARIOS).index(s['esc']),
                  C.SEVERIDADES.index(s['sev'])) for i in idx]
    return np.concatenate(X), np.array(meta)


Xtr, _ = sanas(tr)
Xva, sid_va = sanas(va)
Xte, sid_te = sanas(te)
Fva, meta_va = con_falla(va, 7)
Fte, meta_te = con_falla(te, 11)
dur_va = [len(ses[n]) for n in va]
dur_te = [len(ses[n]) for n in te]
t0 = time.time()
info = dict(tipo=TIPO, W=W, semilla=SEM)
if TIPO == 'conv':
    import tensorflow as tf
    from tensorflow.keras import layers as L, Sequential
    tf.config.threading.set_intra_op_parallelism_threads(HILOS)
    tf.config.threading.set_inter_op_parallelism_threads(1)
    tf.keras.utils.set_random_seed(SEM)
    F = len(C.PIDS)
    m = Sequential([L.Input((W, F)),
                    L.Conv1D(32, 5, padding='same', activation='relu'), L.MaxPooling1D(2),
                    L.Conv1D(16, 5, padding='same', activation='relu'), L.MaxPooling1D(2),
                    L.Conv1D(8, 5, padding='same', activation='relu'),
                    L.UpSampling1D(2), L.Conv1D(16, 5, padding='same', activation='relu'),
                    L.UpSampling1D(2), L.Conv1D(32, 5, padding='same', activation='relu'),
                    L.Conv1D(F, 5, padding='same')])
    m.compile(optimizer=tf.keras.optimizers.Adam(1e-3), loss='mse')
    cb = [tf.keras.callbacks.EarlyStopping(patience=6, restore_best_weights=True),
          tf.keras.callbacks.ReduceLROnPlateau(factor=0.5, patience=3)]
    h = m.fit(Xtr, Xtr, validation_data=(Xva, Xva), epochs=int(os.environ.get('VERA_EPOCAS', 100)), batch_size=128,
              callbacks=cb, verbose=2)
    info['epocas'] = len(h.history['loss'])
    E = {k: ((X - m.predict(X, batch_size=1024, verbose=0)) ** 2).mean(1)
         for k, X in (('val', Xva), ('test', Xte), ('fval', Fva), ('ftest', Fte))}
    ebar = np.percentile(E['val'], 99, axis=0)
    R = {k: v / ebar for k, v in E.items()}
    S = {k: v.max(1) for k, v in R.items()}
else:
    from sklearn.svm import OneClassSVM
    res = lambda X: np.concatenate([X.mean(1), X.std(1), X.min(1), X.max(1)], axis=1)
    s2 = StandardScaler().fit(res(Xtr))
    sub = np.random.default_rng(SEM).choice(len(Xtr), 20000, replace=False)
    oc = OneClassSVM(kernel='rbf', gamma='scale', nu=0.01).fit(s2.transform(res(Xtr[sub])))
    S = {k: -oc.decision_function(s2.transform(res(X))) for k, X in
         (('val', Xva), ('test', Xte), ('fval', Fva), ('ftest', Fte))}
    R = None
info['segundos'] = time.time() - t0


def alerta(sobre, m):
    if m == 1:
        return sobre.copy()
    return np.convolve(sobre.astype(int), np.ones(m, dtype=int), mode='full')[:len(sobre)] >= m


def episodios(al):
    return int(np.sum(al[1:] & ~al[:-1]) + al[0]) if len(al) else 0


def por_serie(s_sano, sid, s_falla, meta, thr, m):
    det, lat = [], []
    seqs = {i: s_sano[sid == i] for i in np.unique(sid)}
    for j in np.unique(meta[:, 0]):
        f = meta[:, 0] == j
        mt = meta[f]
        seq = seqs[mt[0, 1]].copy()
        seq[mt[:, 2]] = s_falla[f]
        pos = np.zeros(len(seq), bool)
        pos[mt[mt[:, 3] >= W // 2, 2]] = True
        al = alerta(seq > thr, m)
        d = bool((al & pos).any())
        det.append(d)
        lat.append((np.argmax(al & pos) - mt[0, 2] + 1) * C.STEP if d else np.nan)
    return np.array(det), np.array(lat, float)


def fa_hora(s_sano, sid, dur, thr, m):
    return sum(episodios(alerta(s_sano[sid == i] > thr, m)) for i in np.unique(sid)) / (sum(dur) / 3600)


thr = np.percentile(S['val'], 99)
pos = meta_te[:, 3] >= W // 2
y = np.r_[np.zeros(len(S['test'])), np.ones(pos.sum())]
sc_ = np.r_[S['test'], S['ftest'][pos]]
info.update(auc_roc=roc_auc_score(y, sc_), auc_pr=average_precision_score(y, sc_),
            recall_ventana=float((S['ftest'][pos] > thr).mean()), fpr_ventana=float((S['test'] > thr).mean()),
            ventanas_test=int(len(S['test'])), umbral=float(thr))
mm = 12
for m in (1, 3, 6, 12):
    if fa_hora(S['val'], sid_va, dur_va, thr, m) <= 0.5:
        mm = m
        break
d, lat = por_serie(S['test'], sid_te, S['ftest'], meta_te, thr, mm)
info.update(m=mm, det_series=float(d.mean()), latencia_mediana=float(np.nanmedian(lat)),
            fa_hora=fa_hora(S['test'], sid_te, dur_te, thr, mm),
            det_por_sev={sev: float(d[meta_te[np.unique(meta_te[:, 0], return_index=True)[1], 5] == k].mean())
                         for k, sev in enumerate(C.SEVERIDADES)})
if R is not None:
    sel = pos & (S['ftest'] > thr)
    sen = [[C.IX[s] for s in C.ESCENARIOS[e]['senales']] for e in C.ESCENARIOS]
    top = np.argmax(R['ftest'][sel], axis=1)
    info['top1'] = float(np.mean([t in sen[e] for t, e in zip(top, meta_te[sel, 4])]))
os.makedirs(os.path.join(C.RES, 'e9'), exist_ok=True)
C.guardar_json(info, os.path.join('e9', '%s_W%d_s%d.json' % (TIPO, W, SEM)))
print({k: v for k, v in info.items()}, flush=True)
