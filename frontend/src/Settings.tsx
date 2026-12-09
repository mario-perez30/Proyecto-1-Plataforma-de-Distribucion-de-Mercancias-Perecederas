import { Languages, Moon, Settings as SettingsIcon, Sun } from 'lucide-react'
import { useState } from 'react'
import { Dialog } from './components'
import { getLang, getTheme, setLang, setTheme, t } from './i18n'
import type { Lang, Theme } from './i18n'

const themes = [{id: 'light', label: 'Claro', icon: Sun}, {id: 'dark', label: 'Oscuro', icon: Moon}] as const
const languages = [{id: 'es', label: 'Español', code: 'ES'}, {id: 'en', label: 'English', code: 'EN'}] as const

/** Botón de la barra lateral que abre los ajustes de tema e idioma. */
export function SettingsButton({onChange}: {onChange: () => void}) {
  const [open, setOpen] = useState(false)
  const theme = getTheme()
  const lang = getLang()
  const chooseTheme = (next: Theme) => { setTheme(next); onChange() }
  const chooseLang = (next: Lang) => { setLang(next); onChange() }
  return <>
    <button type="button" className="rail-settings" aria-haspopup="dialog" aria-expanded={open}
      title={t('Ajustes')} onClick={() => setOpen(true)}>
      <SettingsIcon size={20} strokeWidth={1.7}/><span>{t('Ajustes')}</span>
    </button>
    {open && <Dialog title={t('Ajustes')} className="settings-dialog preferences-dialog" close={() => setOpen(false)}>
      <p>{t('Los cambios se aplican al momento y se guardan en este navegador.')}</p>
      <fieldset className="preference">
        <legend>{t('Tema')}</legend>
        <div className="segmented" role="group" aria-label={t('Tema')}>
          {themes.map(({id, label, icon: Icon}) => <button type="button" key={id} aria-pressed={theme === id}
            onClick={() => chooseTheme(id)}><Icon size={18}/><span>{t(label)}</span></button>)}
        </div>
      </fieldset>
      <fieldset className="preference">
        <legend><Languages size={15}/> {t('Idioma')}</legend>
        <div className="segmented" role="group" aria-label={t('Idioma')}>
          {languages.map(({id, label, code}) => <button type="button" key={id} aria-pressed={lang === id} lang={id}
            onClick={() => chooseLang(id)}><b className="lang-code">{code}</b><span>{label}</span></button>)}
        </div>
      </fieldset>
      <form method="dialog" className="settings-actions"><button className="btn btn-primary">{t('Listo')}</button></form>
    </Dialog>}
  </>
}
