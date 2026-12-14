import { IntlErrorCode, type IntlError } from 'next-intl';

/**
 * next-intl's error handler, for server and client.
 *
 * Registry data goes through the translations too: dropdown options from the catalogue, register
 * and registry names. Most of it has no translation, and is then shown as it is, which is intended.
 * So in a production build a missing message is not logged (it was, once per option on every
 * render, and filled the browser console). In development it still is, and other errors always
 * are, as next-intl does by default.
 */
export function onIntlError(error: IntlError): void {
    if (error.code === IntlErrorCode.MISSING_MESSAGE && process.env.NODE_ENV === 'production') return;
    console.error(error);
}
