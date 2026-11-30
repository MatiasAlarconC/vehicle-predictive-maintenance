"""Figura de la recalibracion por vehiculo (E10)."""
import os
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd
import comun as C

A = pd.read_csv(os.path.join(C.RES, 'e10_sin_recalibrar.csv'))
H = pd.read_csv(os.path.join(C.RES, 'e10_horas_calibracion.csv'))
plt.rcParams.update({'font.family': 'serif', 'font.serif': ['Times New Roman', 'DejaVu Serif'], 'font.size': 9})
fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.7), gridspec_kw=dict(width_ratios=[1.25, 1]))
A = A.assign(n=A.vehiculo.str.replace('car', '').astype(int)).sort_values('n')
ax[0].bar(['V%d' % v for v in A.n], 100 * A.pct_tiempo_en_alerta, color='#7a7a7a')
ax[0].axhline(0.7, color='k', ls='--', lw=0.8)
ax[0].text(len(A) - 0.5, 4, 'Toyota Etios (referencia): < 1%', ha='right', va='bottom', fontsize=8)
ax[0].set_ylabel('Ventanas sanas en alerta (%)')
ax[0].set_title('(a) Sin recalibrar', fontsize=9)
ax[0].tick_params(axis='x', labelsize=7, rotation=90)
ax[0].set_ylim(0, 105)
G = H.groupby('horas').agg(fa=('fa_hora', 'mean'), fa_de=('fa_hora', 'std'), det=('det', 'mean'), det_de=('det', 'std')).reset_index()
G = G[G.horas < 11]
ax[1].errorbar(G.horas, G.fa, yerr=G.fa_de, marker='o', color='k', capsize=3, lw=1, ms=4, label='Falsas alarmas/h')
ax[1].axhline(0.5, color='k', ls=':', lw=0.8)
ax[1].set_xlabel('Horas de operación sana para recalibrar')
ax[1].set_ylabel('Falsas alarmas por hora')
ax[1].set_xticks(G.horas)
ax2 = ax[1].twinx()
ax2.errorbar(G.horas, 100 * G.det, yerr=100 * G.det_de.fillna(0), marker='s', color='#7a7a7a', capsize=3, lw=1, ms=4, ls='--')
ax2.set_ylabel('Series con falla detectadas (%)', color='#555555')
ax2.set_ylim(0, 105)
ax[1].set_title('(b) Recalibrado', fontsize=9)
fig.tight_layout()
fig.savefig(os.path.join(C.FIG, 'fig_calibracion.png'), dpi=300)
print('ok')
