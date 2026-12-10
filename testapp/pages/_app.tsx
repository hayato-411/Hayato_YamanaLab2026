import { useRouter } from 'next/router'
import BackendStatus from '../components/backendStatus'
import ResumeTracker from '../components/resumeTracker'
import 'katex/dist/katex.min.css'
import '../styles/globals.css'
import { createContext, useState } from 'react'
import { settingsList } from '../util/settings'
import { useBlockHistoryNavigation } from '../util/blockHistoryNavigation'

export const UserSettings = createContext(null);

function MyApp({ Component, pageProps }) {
    const router = useRouter()
    useBlockHistoryNavigation()
    const settings = settingsList()
    const initSettings = settings.init
    const [userSettings, setUserSettings] = useState(settings.user)
    const [tempSettings, setTempSettings] = useState({max_page: 1, active_page: 1})
    const value = {
        initSettings,
        userSettings,
        setUserSettings,
        tempSettings,
        setTempSettings
    }

    return (
        <UserSettings.Provider value={value}>
            <Component key={router.asPath} {...pageProps} />
            <BackendStatus />
            <ResumeTracker />
        </UserSettings.Provider>
    )
}

export default MyApp
