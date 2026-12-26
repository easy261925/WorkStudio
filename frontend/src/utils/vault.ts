import {API} from '../api/client';

export function vaultFilename(path: string): string {
  return (path || '').split(/[\\/]/).pop() || '';
}

export function vaultDisplayName(path: string): string {
  return vaultFilename(path).replace(/^[a-f\d]{64}_(?:[a-f\d]{32}_|[a-f\d]{8}-[a-f\d-]{27,28}_)?/i, '');
}

export function vaultUrl(path: string, action: 'view' | 'download'): string {
  return `${API}/vault/${action}/${encodeURIComponent(vaultFilename(path))}`;
}
