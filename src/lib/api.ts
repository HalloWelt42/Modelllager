// Schnittstelle der Oberfläche zum App-Kern. Alle Befehle gehen an den Worker (worker/service.py); dieselben Befehle
// kann später eine Heimnetz-Auslieferung anbieten, ohne dass sich die Oberfläche ändert.
import { invoke, isTauri } from '@tauri-apps/api/core';

export const native = isTauri();
export const preview = false;

export async function request<T = any>(
  method: string,
  params: Record<string, any> = {},
): Promise<T> {
  if (!native)
    throw new Error(
      'Bitte die Desktop-App öffnen. Diese Browseransicht hat keinen Zugriff auf den Bestand.',
    );
  return invoke<T>('worker_request', { method, params });
}
