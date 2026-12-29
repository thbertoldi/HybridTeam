import { ref } from 'vue'

// The UI preference and the language of a task are independent.
function currentLanguage() {
  try {
    const saved = localStorage.getItem('studio-language')
    if (saved === 'pt' || saved === 'en') return saved
  } catch { /* Storage may be disabled in a private browser. */ }
  return (document.documentElement.lang === 'pt-BR' || navigator.language?.startsWith('pt')) ? 'pt' : 'en'
}

export const pt = ref(currentLanguage() === 'pt')
export const t = (en, br) => pt.value ? br : en
export function setLanguage(value) {
  pt.value = value === 'pt'
  document.documentElement.lang = t('en', 'pt-BR')
  try { localStorage.setItem('studio-language', t('en', 'pt')) } catch { /* Keep this session's choice. */ }
}
document.documentElement.lang = t('en', 'pt-BR')
