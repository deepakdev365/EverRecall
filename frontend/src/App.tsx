import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AppLayout } from './layouts/AppLayout';
import { ChatPage } from './pages/ChatPage';
import { MemoryExplorerPage } from './pages/MemoryExplorerPage';
import { MemoryHistoryPage } from './pages/MemoryHistoryPage';
import { TokenComparisonPage } from './pages/TokenComparisonPage';

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout />}>
          <Route path="/" element={<ChatPage />} />
          <Route path="/chat" element={<ChatPage />} />
          <Route path="/memories" element={<MemoryExplorerPage />} />
          <Route path="/comparison" element={<TokenComparisonPage />} />
          <Route path="/history" element={<MemoryHistoryPage />} />
          <Route path="/memories/:memoryId/history" element={<MemoryHistoryPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
