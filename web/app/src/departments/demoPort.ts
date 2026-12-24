import { practiceFetch, type Figures } from '../home/practice';
import { createHttpDepartmentsPort } from './httpPort';
import type { DepartmentsPort } from './types';

/** The online demo's practice company (WEB-062): the product's own adapter, answered from figures already read. */
export const createPracticeDepartmentsPort = (data: Figures, onFresh?: (data: Figures) => void): DepartmentsPort =>
  createHttpDepartmentsPort({ fetch: practiceFetch(data, onFresh) });
