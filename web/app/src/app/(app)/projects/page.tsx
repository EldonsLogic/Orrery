'use client';

import { useLocale, useTranslations } from 'next-intl';
import { ProjectsScreen } from '../../../components/projects/ProjectsScreen';
import { projectsFixture } from '../../../components/projects/fixture';
import type { Locale } from '../../../components/projects/logic';
import { useOpens, useSession } from '../../../components/shell/SessionProvider';
import { viewsOf } from '../../../access/pages';
import { Spinner } from '../../../ui/Spinner';

// WEB-032: fixtures only. Not wired to the live host.
export default function ProjectsPage() {
  const t = useTranslations('projects');
  const locale = useLocale() as Locale;
  const { session, access } = useSession();
  const opens = useOpens();
  if (session.status !== 'ready') return <Spinner label={t('loading')} />;
  const mine = opens('/projects/') ? viewsOf(access.plan, session.claims.roles, 'projects') : [];
  const views = projectsFixture.views.filter((v) => mine.includes(v.id));
  return <ProjectsScreen t={t} locale={locale} data={projectsFixture} views={views} />;
}
