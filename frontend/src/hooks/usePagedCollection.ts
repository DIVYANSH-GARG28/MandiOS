import { useEffect, useState } from 'react';
import type { CollectionPage } from '../services/api';

type LoadPage<T> = (cursor: string | null, signal: AbortSignal) => Promise<CollectionPage<T>>;
const firstPage = [null];

export function usePagedCollection<T>(load: LoadPage<T>) {
  const [navigation, setNavigation] = useState<{ load: LoadPage<T>; cursors: (string | null)[] }>();
  const [revision, setRevision] = useState(0);
  const cursors = navigation?.load === load ? navigation.cursors : firstPage;
  const cursor = cursors[cursors.length - 1];
  const [result, setResult] = useState<{
    load: LoadPage<T>;
    cursor: string | null;
    revision: number;
    page?: CollectionPage<T>;
    error?: string;
  }>();

  useEffect(() => {
    const controller = new AbortController();
    load(cursor, controller.signal).then(page => {
      if (!controller.signal.aborted) setResult({ load, cursor, revision, page });
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        setResult({ load, cursor, revision, error: error instanceof Error ? error.message : 'Could not load this page.' });
      }
    });
    return () => controller.abort();
  }, [load, cursor, revision]);

  const current = result?.load === load && result.cursor === cursor && result.revision === revision ? result : undefined;
  const nextCursor = current?.page?.nextCursor;
  const previous = cursors.length > 1
    ? () => setNavigation({ load, cursors: cursors.slice(0, -1) })
    : undefined;
  const next = nextCursor
    ? () => setNavigation({ load, cursors: [...cursors, nextCursor] })
    : undefined;

  return {
    items: current?.page?.items ?? [],
    loading: !current,
    error: current?.error,
    reload: () => setRevision(value => value + 1),
    restart: () => {
      setNavigation(undefined);
      setRevision(value => value + 1);
    },
    pagination: { previous, next, loading: !current },
  };
}
