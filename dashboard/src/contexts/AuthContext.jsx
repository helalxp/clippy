import { createContext, useContext, useEffect, useState } from 'react';
import { getApiUrl } from '../config';

const AuthContext = createContext(null);
const refreshMe = async () => null;

// eslint-disable-next-line react-refresh/only-export-components
export const useAuth = () => useContext(AuthContext);

export function AuthProvider({ children }) {
  const [config, setConfig] = useState({});
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    fetch(getApiUrl('/api/config'))
      .then((response) => response.json())
      .then((value) => { if (active) setConfig(value); })
      .catch(() => {})
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  const value = {
    billingEnabled: false,
    localLlm: config.localLlm || null,
    jobRetentionSeconds: config.jobRetentionSeconds || null,
    loading,
    signingIn: false,
    googleAuthEnabled: false,
    user: null,
    me: null,
    plan: null,
    entitled: false,
    minutes: null,
    isSignedIn: false,
    isManaged: false,
    refreshMe,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
