// Адрес сервера и ключи. Задаются в файле .env (см. .env.example) или прямо здесь.
// Веб-версия, которую отдаёт сам сервер (адрес пустой): ходим на тот же адрес, с которого открыта страница.
const webOrigin = typeof window !== "undefined" && window.location?.origin?.startsWith("http") ? window.location.origin : "";
export const API_URL = process.env.EXPO_PUBLIC_API_URL || webOrigin || "http://localhost:8080";
export const GOOGLE_WEB_CLIENT_ID = process.env.EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID ?? "";
export const GOOGLE_IOS_CLIENT_ID = process.env.EXPO_PUBLIC_GOOGLE_IOS_CLIENT_ID ?? "";
export const REVENUECAT_IOS_KEY = process.env.EXPO_PUBLIC_REVENUECAT_IOS_KEY ?? "";
export const REVENUECAT_ANDROID_KEY = process.env.EXPO_PUBLIC_REVENUECAT_ANDROID_KEY ?? "";
// Вход без Apple/Google, только для тестов с сервером, где DEV_LOGIN=1
export const DEV_LOGIN = process.env.EXPO_PUBLIC_DEV_LOGIN === "1";
// Отчёты о падениях приложения (sentry.io, бесплатный тариф). Пусто: отчёты выключены
export const SENTRY_DSN = process.env.EXPO_PUBLIC_SENTRY_DSN ?? "";
