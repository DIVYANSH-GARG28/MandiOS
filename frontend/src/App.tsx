import React, { useState, useEffect, useCallback } from 'react';
import { Navigation } from './components/Navigation';
import { VoiceWorkspace } from './pages/VoiceWorkspace';
import { Orders } from './pages/Orders';
import { Inventory } from './pages/Inventory';
import { Customers } from './pages/Customers';
import { Approvals } from './pages/Approvals';
import { TallySync } from './pages/TallySync';
import { Dashboard } from './pages/Dashboard';
import { Settings } from './pages/Settings';
import { WalkthroughModal } from './components/WalkthroughModal';
import { MobileMenuModal } from './components/MobileMenuModal';
import { LoginModal } from './components/LoginModal';
import { User, Warehouse } from './types';
import {
  fetchWarehouses,
  fetchDemoUsers,
  fetchUserDirectory,
  fetchPendingApprovalsCount,
  fetchPendingTallyCount,
  getAuthToken,
  verifySession,
  logoutUser,
  setUnauthorizedHandler,
} from './services/api';
import { Language } from './services/i18n';
import { ScreenId } from './config/navigation';

export const App: React.FC = () => {
  const [currentTab, setCurrentTab] = useState<ScreenId>('dashboard');
  const [currentLang, setCurrentLang] = useState<Language>('hinglish');
  const [isWalkthroughOpen, setIsWalkthroughOpen] = useState<boolean>(false);
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState<boolean>(false);
  const [isLoginModalOpen, setIsLoginModalOpen] = useState<boolean>(() => !getAuthToken());

  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [selectedWarehouse, setSelectedWarehouse] = useState<Warehouse | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [currentUser, setCurrentUser] = useState<User | null>(null);
  const [sessionExpiredBanner, setSessionExpiredBanner] = useState<boolean>(false);
  const [contextError, setContextError] = useState<string | null>(null);
  const [authChecked, setAuthChecked] = useState<boolean>(() => !getAuthToken());

  const [pendingApprovalsCount, setPendingApprovalsCount] = useState<number>(0);
  const [pendingTallyCount, setPendingTallyCount] = useState<number>(0);
  const [orderQueryFromStock, setOrderQueryFromStock] = useState<string | undefined>(undefined);

  const refreshBadges = useCallback((role?: User['role']) => {
    const activeRole = role || currentUser?.role;
    if (activeRole === 'owner' || activeRole === 'accountant') {
      fetchPendingApprovalsCount()
        .then(setPendingApprovalsCount)
        .catch(() => {});

      fetchPendingTallyCount()
        .then(setPendingTallyCount)
        .catch(() => {});
    } else {
      setPendingApprovalsCount(0);
      setPendingTallyCount(0);
    }
  }, [currentUser?.role]);

  const loadAuthenticatedContext = useCallback((user: User) => {
    fetchWarehouses()
      .then(whs => {
        setWarehouses(whs);
        setSelectedWarehouse(prev => prev || whs[0] || null);
        setContextError(null);
      })
      .catch(err => setContextError(err?.message || 'Failed to load warehouses'));

    fetchDemoUsers()
      .then(uList => setUsers(uList))
      .catch(err => setContextError(err?.message || 'Failed to load user directory'));

    refreshBadges(user.role);
  }, [refreshBadges]);

  const loadContextRef = React.useRef(loadAuthenticatedContext);
  useEffect(() => {
    loadContextRef.current = loadAuthenticatedContext;
  }, [loadAuthenticatedContext]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setCurrentUser(null);
      setSessionExpiredBanner(true);
      setIsLoginModalOpen(true);
    });

    fetchUserDirectory()
      .then(uList => setUsers(uList))
      .catch(() => {});

    const existingToken = getAuthToken();
    if (existingToken) {
      verifySession()
        .then(res => {
          setCurrentUser(res.user);
          loadContextRef.current(res.user);
          setAuthChecked(true);
        })
        .catch(() => {
          setCurrentUser(null);
          setIsLoginModalOpen(true);
          setAuthChecked(true);
        });
    }

    return () => setUnauthorizedHandler(null);
  }, []);

  const handleAuthenticated = (user: User) => {
    setCurrentUser(user);
    setSessionExpiredBanner(false);
    setIsLoginModalOpen(false);
    // Reset to dashboard if switching to role without access to current tab
    if (currentTab === 'approvals' && user.role !== 'owner') {
      setCurrentTab('dashboard');
    }
    if (currentTab === 'tally' && user.role === 'operator') {
      setCurrentTab('dashboard');
    }
    loadAuthenticatedContext(user);
  };

  const handleLogout = async () => {
    await logoutUser();
    setCurrentUser(null);
    setIsLoginModalOpen(true);
  };

  const handleTabChange = (tab: ScreenId | 'menu') => {
    if (tab === 'menu') {
      setIsMobileMenuOpen(true);
    } else {
      setCurrentTab(tab);
    }
  };

  const handleStartOrderForProduct = (_sku: string, _brand: string, model: string) => {
    setOrderQueryFromStock(`Sharma Traders ke liye 50 pieces ${model} ka order banao`);
    setCurrentTab('voice');
  };

  if (!authChecked) {
    return (
      <div className="min-h-screen bg-[#F8FAFC] flex items-center justify-center">
        <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-blue-600" />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-mandi-canvas text-[#0F172A] flex flex-col font-sans">
      {currentUser ? (
        <>
          <Navigation
            currentTab={currentTab}
            onTabChange={handleTabChange}
            currentUser={currentUser}
            onRequestRoleSwitch={() => setIsLoginModalOpen(true)}
            onLogout={handleLogout}
            warehouses={warehouses}
            selectedWarehouse={selectedWarehouse}
            onWarehouseChange={(wh) => setSelectedWarehouse(wh)}
            pendingApprovalsCount={pendingApprovalsCount}
            pendingTallyCount={pendingTallyCount}
            currentLang={currentLang}
            onLangChange={setCurrentLang}
            onOpenHelp={() => setIsWalkthroughOpen(true)}
          />

          <main key={currentUser.id} className="flex-1 lg:pl-64 pb-20 sm:pb-6">
            <div className="max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6">
            {contextError && (
              <div className="mb-4 p-3 bg-red-50 border border-red-200 rounded-xl text-xs text-red-700 font-bold flex items-center justify-between">
                <span>{contextError}</span>
                <button type="button" onClick={() => setContextError(null)} className="underline ml-3">Dismiss</button>
              </div>
            )}
            {currentTab === 'dashboard' && (
              <Dashboard
                currentUser={currentUser}
                selectedWarehouse={selectedWarehouse}
                currentLang={currentLang}
                onNavigateToVoice={() => setCurrentTab('voice')}
                onNavigateToApprovals={() => setCurrentTab('approvals')}
                onNavigateToTally={() => setCurrentTab('tally')}
                onNavigateToInventory={() => setCurrentTab('inventory')}
                onNavigateToOrders={() => setCurrentTab('orders')}
                onOpenHelp={() => setIsWalkthroughOpen(true)}
              />
            )}

            {currentTab === 'voice' && (
              <VoiceWorkspace
                currentUser={currentUser}
                warehouses={warehouses}
                selectedWarehouse={selectedWarehouse}
                onOrderCreated={() => refreshBadges()}
                onNavigateToOrders={() => setCurrentTab('orders')}
                onNavigateToApprovals={() => setCurrentTab('approvals')}
                initialProductQuery={orderQueryFromStock}
                onConsumeInitialQuery={() => setOrderQueryFromStock(undefined)}
              />
            )}

            {currentTab === 'orders' && (
              <Orders
                currentUser={currentUser}
                onOrdersUpdated={() => refreshBadges()}
              />
            )}

            {currentTab === 'inventory' && (
              <Inventory
                currentUser={currentUser}
                warehouses={warehouses}
                selectedWarehouse={selectedWarehouse}
                onStartOrderForProduct={handleStartOrderForProduct}
              />
            )}

            {currentTab === 'customers' && <Customers />}

            {currentTab === 'approvals' && (
              <Approvals
                currentUser={currentUser}
                onRefreshCount={() => refreshBadges()}
                pendingCount={pendingApprovalsCount}
              />
            )}

            {currentTab === 'tally' && <TallySync />}

            {currentTab === 'settings' && (
              <Settings
                warehouses={warehouses}
                users={users}
                currentUser={currentUser}
                onUserChange={handleAuthenticated}
                onSessionExpired={() => {
                  setSessionExpiredBanner(true);
                  setIsLoginModalOpen(true);
                }}
              />
            )}
            </div>
          </main>

          <WalkthroughModal
            isOpen={isWalkthroughOpen}
            onClose={() => setIsWalkthroughOpen(false)}
            currentLang={currentLang}
          />

          <MobileMenuModal
            isOpen={isMobileMenuOpen}
            onClose={() => setIsMobileMenuOpen(false)}
            onSelectTab={(tab) => setCurrentTab(tab)}
            currentUser={currentUser}
            currentLang={currentLang}
            pendingApprovalsCount={pendingApprovalsCount}
            pendingTallyCount={pendingTallyCount}
          />

          <footer className="bg-white border-t border-slate-200 py-3.5 mt-auto hidden sm:block lg:pl-64">
            <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between text-xs text-slate-500 gap-2">
              <div className="flex items-center space-x-2">
                <span className="font-extrabold text-slate-800">MandiFlow OS v1.0.0</span>
                <span>•</span>
                <span>Delhi NCR Lighting & Electrical Wholesale Voice Platform</span>
              </div>
              <div>
                <span>Theme: Light B2B SaaS • Authenticated Session</span>
              </div>
            </div>
          </footer>
        </>
      ) : (
        <div className="flex-1 flex items-center justify-center p-6 text-center text-slate-500 text-sm">
          Sign in required to access MandiFlow OS.
        </div>
      )}

      <LoginModal
        users={users}
        isOpen={isLoginModalOpen || !currentUser}
        canClose={!!currentUser}
        onClose={() => setIsLoginModalOpen(false)}
        onAuthenticated={handleAuthenticated}
        sessionExpired={sessionExpiredBanner}
      />
    </div>
  );
};

export default App;
