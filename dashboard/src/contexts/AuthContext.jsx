import { createContext, useContext, useEffect, useState } from 'react';
import { getApiUrl } from '../config';

const AuthContext = createContext(null);

// eslint-disable-next-line react-refresh/only-export-components
export const useAuth = () => useContext(AuthContext);

export function AuthProvider({ children }) {
  const [config, setConfig] = useState({});

  useEffect(() => {
    let active = true;
    fetch(getApiUrl('/api/config'))
      .then((response) => response.json())
      .then((value) => { if (active) setConfig(value); })
      .catch(() => {});
    return () => { active = false; };
  }, []);

  const value = {
    localLlm: config.localLlm || null,
    jobRetentionSeconds: config.jobRetentionSeconds || null,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
