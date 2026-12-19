jest.mock('@/lib/storage', () => ({
  storage: { getItem: () => null, setItem: () => undefined, removeItem: () => undefined },
}));

it('uses local plural forms even when the device lacks Intl.PluralRules', () => {
  const native = Object.getOwnPropertyDescriptor(Intl, 'PluralRules');
  Reflect.deleteProperty(Intl, 'PluralRules');
  try {
    jest.isolateModules(() => {
      const { default: i18n } = jest.requireActual<typeof import('./index')>('./index');
      const days = (lng: string, count: number) => i18n.t('home.inDays', { lng, count });
      expect(days('pl', 9)).toBe('Za 9 dni');
      expect(days('ru', 21)).toBe('Через 21 день');
      expect(days('ru', 22)).toBe('Через 22 дня');
      expect(days('ru', 25)).toBe('Через 25 дней');
      expect(days('lt', 21)).toBe('Po 21 dienos');
      expect(days('en', 9)).toBe('In 9 days');
    });
  } finally {
    if (native) Object.defineProperty(Intl, 'PluralRules', native);
    else Reflect.deleteProperty(Intl, 'PluralRules');
  }
});
