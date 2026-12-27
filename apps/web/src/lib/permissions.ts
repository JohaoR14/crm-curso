import type { User } from './types';

export function can(user: User, module: string, action: 'view' | 'create' | 'edit' | 'delete'): boolean {
  if (!user.permissions) {
    return user.role === 'owner' || user.role === 'admin';
  }
  const mod = (user.permissions as Record<string, Record<string, boolean>>)[module];
  return mod ? Boolean(mod[action]) : false;
}

export function isOwnerOrAdmin(user: User): boolean {
  return user.role === 'owner' || user.role === 'admin';
}
