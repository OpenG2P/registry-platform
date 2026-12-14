'use client';

import type { ComponentProps } from 'react';
import { NextIntlClientProvider } from 'next-intl';
import { onIntlError } from './intl-errors';

/**
 * next-intl's provider with the app's error handler. A handler is a function, which a Server
 * Component cannot pass, so the layout renders this instead of NextIntlClientProvider and passes
 * what that would have read from the request config itself: locale, messages and time zone
 * (the config sets no formats or `now`).
 */
export default function IntlProvider(props: Omit<ComponentProps<typeof NextIntlClientProvider>, 'onError'>) {
    return <NextIntlClientProvider {...props} onError={onIntlError} />;
}
