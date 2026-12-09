'use client';
import { createContext, useContext } from 'react';
import type { Catalog } from './data';
const Context = createContext<Catalog | null>(null);
export function CatalogProvider({ catalog, children }: { catalog: Catalog; children: React.ReactNode }) {
  return <Context.Provider value={catalog}>{children}</Context.Provider>;
}
export function useCatalog() {
  const catalog = useContext(Context);
  if (!catalog) throw new Error('CatalogProvider is required');
  return catalog;
}
