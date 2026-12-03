import React, { useState, useEffect, useCallback } from 'react';
import { getWards, getAlerts, getAdminSmsLogs, sendAdminTestSms, getAdminSmsRecipients, sendAdminDirectSms } from '../../api';
import TriggerAlertModal from '../TriggerAlertModal';
import DisseminationLog from '../DisseminationLog';
import { AlertOctagon, Send, RefreshCw, MapPin, MessageSquareText, CheckCircle2, AlertCircle, Users } from 'lucide-react';

export default function AdminAlertsView({ onShowToast }) {
  const [wards, setWards] = useState([]);
  const [selectedWardId, setSelectedWardId] = useState('');
  const [alerts, setAlerts] = useState([]);
  const [isLoadingAlerts, setIsLoadingAlerts] = useState(true);
  const [alertsError, setAlertsError] = useState(null);
  const [isTriggerModalOpen, setIsTriggerModalOpen] = useState(false);
  const [isLoadingWards, setIsLoadingWards] = useState(true);
  const [wardsError, setWardsError] = useState(null);
  const [lastTriggerSmsSummary, setLastTriggerSmsSummary] = useState(null);
  const [smsLogsData, setSmsLogsData] = useState({ sms_mode: 'console', sms_enabled: false, min_risk_level: 'Warning', logs: [] });
  const [isLoadingSmsLogs, setIsLoadingSmsLogs] = useState(true);
  const [smsLogsError, setSmsLogsError] = useState(null);
  const [smsRecipientsData, setSmsRecipientsData] = useState({ sms_mode: 'console', total_registered: 0, total_opted_in: 0, recipients: [] });
  const [isLoadingRecipients, setIsLoadingRecipients] = useState(true);
  const [recipientsError, setRecipientsError] = useState(null);
  const [recipientDistrictFilter, setRecipientDistrictFilter] = useState('ALL');
  const [selectedRecipientIds, setSelectedRecipientIds] = useState([]);
  const [directSmsMessage, setDirectSmsMessage] = useState('');
  const [isSendingDirectSms, setIsSendingDirectSms] = useState(false);
  const [directSmsResult, setDirectSmsResult] = useState(null);
  const [testPhone, setTestPhone] = useState('');
  const [isSendingTestSms, setIsSendingTestSms] = useState(false);
  const [testSmsResult, setTestSmsResult] = useState(null);

  const loadAlerts = useCallback(async () => {
    try {
      const data = await getAlerts();
      setAlerts(data || []);
      setAlertsError(null);
    } catch (err) {
      setAlertsError(err.message || 'Failed to fetch alert dissemination log');
    } finally {
      setIsLoadingAlerts(false);
    }
  }, []);

  const loadSmsLogs = useCallback(async () => {
    try {
      const data = await getAdminSmsLogs();
      if (data) {
        setSmsLogsData(data);
      }
      setSmsLogsError(null);
    } catch (err) {
      setSmsLogsError(err.message || 'Failed to load SMS alert logs');
    } finally {
      setIsLoadingSmsLogs(false);
    }
  }, []);

  const loadSmsRecipients = useCallback(async () => {
    try {
      const data = await getAdminSmsRecipients();
      if (data) {
        setSmsRecipientsData(data);
      }
      setRecipientsError(null);
    } catch (err) {
      console.error('[AdminAlertsView] Failed to load SMS recipients:', err);
      setRecipientsError(err.message || 'Failed to load registered SMS recipients');
    } finally {
      setIsLoadingRecipients(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    getWards()
      .then((data) => {
        if (!active) return;
        setWards(data || []);
        setSelectedWardId((current) => current || data?.[0]?.id || '');
        setWardsError(null);
      })
      .catch((err) => {
        if (active) {
          console.error('[AdminAlertsView] Failed to load wards:', err);
          setWardsError(err.message || 'Failed to load wards.');
        }
      })
      .finally(() => {
        if (active) setIsLoadingWards(false);
      });
    getAlerts()
      .then((data) => {
        if (active) {
          setAlerts(data || []);
          setAlertsError(null);
        }
      })
      .catch((err) => {
        if (active) setAlertsError(err.message || 'Failed to fetch alert dissemination log');
      })
      .finally(() => {
        if (active) setIsLoadingAlerts(false);
      });
    getAdminSmsLogs()
      .then((data) => {
        if (active && data) {
          setSmsLogsData(data);
          setSmsLogsError(null);
        }
      })
      .catch((err) => {
        if (active) setSmsLogsError(err.message || 'Failed to load SMS alert logs');
      })
      .finally(() => {
        if (active) setIsLoadingSmsLogs(false);
      });
    getAdminSmsRecipients()
      .then((data) => {
        if (active && data) {
          setSmsRecipientsData(data);
          setRecipientsError(null);
        }
      })
      .catch((err) => {
        if (active) {
          console.error('[AdminAlertsView] Failed to load SMS recipients:', err);
          setRecipientsError(err.message || 'Failed to load registered SMS recipients');
        }
      })
      .finally(() => {
        if (active) setIsLoadingRecipients(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const selectedWard = wards.find((w) => w.id === selectedWardId) || wards[0] || null;
  const districtOptions = [...new Set(wards.map((w) => w.district).filter(Boolean))].sort();
  const filteredRecipients = (smsRecipientsData.recipients || []).filter((r) =>
    recipientDistrictFilter === 'ALL'
      ? true
      : (r.district || '').toLowerCase() === recipientDistrictFilter.toLowerCase()
  );
  const filteredOptedInRecipients = filteredRecipients.filter((r) => r.sms_opt_in);
  const selectedWardOptedInCount = (smsRecipientsData.recipients || []).filter(
    (r) => r.sms_opt_in && selectedWard && (r.district || '').toLowerCase() === (selectedWard.district || '').toLowerCase()
  ).length;

  const handleAlertTriggered = async (result) => {
    const apiResult = result.apiResult || {};
    const summary = apiResult.dispatch_summary || {};
    const smsScheduled = Boolean(summary.sms_scheduled);
    const smsCount = summary.sms_recipient_count ?? 0;
    const smsMode = apiResult.sms_mode || summary.sms_mode || 'console';

    setLastTriggerSmsSummary({
      wardName: result.wardName || 'selected ward',
      district: result.district || '',
      smsScheduled,
      smsCount,
      smsMode,
    });

    if (onShowToast) {
      if (smsScheduled && smsMode !== 'textbee') {
        onShowToast(`Alert logged for ${result.wardName || 'ward'}; SMS simulated/logged in console mode for ${smsCount} citizen(s).`);
      } else if (smsScheduled) {
        onShowToast(`Alert dispatched for ${result.wardName || 'ward'}; SMS queued via TextBee for ${smsCount} citizen(s).`);
      } else {
        onShowToast(`Alert logged for ${result.wardName || 'selected ward'} (no SMS scheduled).`);
      }
    }
    setIsLoadingAlerts(true);
    setIsLoadingSmsLogs(true);
    await Promise.all([loadAlerts(), loadSmsLogs(), loadSmsRecipients()]);
  };

  const refreshAlerts = () => {
    setIsLoadingAlerts(true);
    setIsLoadingSmsLogs(true);
    setIsLoadingRecipients(true);
    setAlertsError(null);
    setSmsLogsError(null);
    void loadAlerts();
    void loadSmsLogs();
    void loadSmsRecipients();
  };

  const toggleRecipientSelection = (id) => {
    setSelectedRecipientIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const handleSelectAllOptedIn = () => {
    setSelectedRecipientIds(filteredOptedInRecipients.map((r) => r.id));
  };

  const handleSendDirectSms = async (e) => {
    e.preventDefault();
    if (!directSmsMessage.trim()) return;
    setIsSendingDirectSms(true);
    setDirectSmsResult(null);
    try {
      const activeSelectedIds = selectedRecipientIds.filter((id) =>
        filteredOptedInRecipients.some((r) => r.id === id)
      );
      const res = await sendAdminDirectSms({
        district: activeSelectedIds.length > 0 ? null : recipientDistrictFilter,
        userIds: activeSelectedIds,
        message: directSmsMessage.trim(),
      });
      const mode = res.sms_mode || smsLogsData.sms_mode || 'console';
      const isConsole = res.status === 'console' || mode !== 'textbee';
      const namesPreview = (res.recipients || [])
        .map((r) => `${r.full_name} (${r.phone_number})`)
        .join(', ');

      if (res.status === 'no_recipients') {
        setDirectSmsResult({
          kind: 'error',
          message: 'No opted-in registered phone numbers match the current selection.',
        });
      } else if (isConsole) {
        setDirectSmsResult({
          kind: 'info',
          message: `Direct SMS simulated/logged in console mode for ${res.attempted} registered user(s): ${namesPreview}. (Not delivered — SMS_ENABLED=false or missing TextBee credentials.)`,
        });
      } else if (res.sent > 0) {
        setDirectSmsResult({
          kind: 'success',
          message: `Direct SMS sent via TextBee to ${res.sent} registered user(s): ${namesPreview}.`,
        });
        setDirectSmsMessage('');
      } else {
        setDirectSmsResult({
          kind: 'error',
          message: `Direct SMS failed for ${res.failed} recipient(s). Check delivery log below.`,
        });
      }
      setIsLoadingSmsLogs(true);
      await loadSmsLogs();
    } catch (err) {
      setDirectSmsResult({
        kind: 'error',
        message: err.message || 'Failed to send direct SMS.',
      });
    } finally {
      setIsSendingDirectSms(false);
    }
  };

  const handleSendTestSms = async (e) => {
    e.preventDefault();
    if (!testPhone.trim()) return;
    setIsSendingTestSms(true);
    setTestSmsResult(null);
    try {
      const res = await sendAdminTestSms(testPhone.trim());
      const mode = res.sms_mode || smsLogsData.sms_mode || 'console';
      const isConsole = res.status === 'console' || mode !== 'textbee';
      setTestSmsResult({
        kind: res.sent ? 'success' : isConsole ? 'info' : 'error',
        message: isConsole
          ? `Test SMS simulated/logged in console mode for ${res.phone_number} (not delivered).`
          : res.sent
          ? `Test SMS accepted by TextBee for ${res.phone_number}.`
          : `Test SMS failed: ${res.detail || res.status}`,
      });
      setIsLoadingSmsLogs(true);
      await loadSmsLogs();
    } catch (err) {
      setTestSmsResult({
        kind: 'error',
        message: err.message || 'Failed to send test SMS.',
      });
    } finally {
      setIsSendingTestSms(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Top Header & Ward Alert Dispatcher Bar */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-2xs space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <span className="p-1.5 bg-red-100 text-red-700 rounded-lg font-bold">
                <AlertOctagon className="w-5 h-5" />
              </span>
              <h2 className="text-xl font-black text-slate-900 tracking-tight">
                Emergency Alert Dispatch & Command
              </h2>
            </div>
            <p className="text-xs text-slate-500 mt-1 font-medium">
              Prepare officer-initiated WhatsApp alert links and dispatch SMS alerts via TextBee (or console mode) to opted-in district citizens.
            </p>
          </div>

          <button
            type="button"
            onClick={refreshAlerts}
            disabled={isLoadingAlerts}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg text-xs font-bold transition-all cursor-pointer self-start sm:self-auto"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoadingAlerts ? 'animate-spin' : ''}`} />
            <span>Refresh Log</span>
          </button>
        </div>

        {/* Ward Selector Controls */}
        <div className="pt-3 border-t border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2">
              <MapPin className="w-4 h-4 text-slate-500" />
              <label htmlFor="ward-select" className="text-xs font-bold text-slate-700 uppercase tracking-wider">
                Target Sector / Ward:
              </label>
            </div>
            <select
              id="ward-select"
              value={selectedWardId}
              onChange={(e) => setSelectedWardId(e.target.value)}
              disabled={isLoadingWards || wards.length === 0}
              className="px-3 py-2 bg-slate-50 border border-slate-300 rounded-lg text-xs font-semibold text-slate-900 focus:outline-none focus:ring-2 focus:ring-red-600 cursor-pointer min-w-[220px]"
            >
              {wards.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name} ({w.district}) — {w.riskLevel}
                </option>
              ))}
            </select>

            {selectedWard && (
              <span className={`px-2.5 py-1 rounded-full text-[11px] font-bold uppercase tracking-wider ${
                selectedWard.riskLevel === 'CRITICAL' ? 'bg-red-100 text-red-800 border border-red-200' :
                selectedWard.riskLevel === 'WARNING' ? 'bg-amber-100 text-amber-800 border border-amber-200' :
                'bg-emerald-100 text-emerald-800 border border-emerald-200'
              }`}>
                Risk: {selectedWard.riskLevel} ({selectedWard.riskScore || 0}/100)
              </span>
            )}
          </div>

          {wardsError && (
              <p role="alert" className="text-sm text-red-700">{wardsError}</p>
          )}

          <button
            type="button"
            onClick={() => setIsTriggerModalOpen(true)}
            disabled={!selectedWard}
            className="flex h-10 items-center justify-center gap-2 px-5 bg-red-600 hover:bg-red-700 text-white rounded-xl text-xs font-bold uppercase tracking-wider transition-all shadow-md active:scale-95 cursor-pointer disabled:opacity-50"
          >
            <Send className="w-4 h-4" />
            <span>Send Alert to Ward</span>
          </button>
        </div>

        {lastTriggerSmsSummary && (
          <div className={`p-3 rounded-lg border text-xs flex items-start gap-2 ${
            lastTriggerSmsSummary.smsScheduled && lastTriggerSmsSummary.smsMode === 'textbee'
              ? 'bg-blue-50 border-blue-200 text-blue-900'
              : 'bg-amber-50 border-amber-200 text-amber-900'
          }`}>
            <MessageSquareText className="w-4 h-4 shrink-0 mt-0.5" />
            <div>
              <span className="font-bold">
                Last Trigger SMS Status ({lastTriggerSmsSummary.wardName}):{' '}
              </span>
              {lastTriggerSmsSummary.smsScheduled ? (
                lastTriggerSmsSummary.smsMode === 'textbee' ? (
                  <span>
                    SMS queued via TextBee for {lastTriggerSmsSummary.smsCount} opted-in citizen(s) in {lastTriggerSmsSummary.district}.
                  </span>
                ) : (
                  <span>
                    SMS simulated/logged in console mode for {lastTriggerSmsSummary.smsCount} opted-in citizen(s) in {lastTriggerSmsSummary.district} (not delivered — SMS_ENABLED=false or missing TextBee credentials).
                  </span>
                )
              ) : (
                <span>
                  No SMS scheduled (0 opted-in citizens or risk below threshold; mode: {lastTriggerSmsSummary.smsMode}).
                </span>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Admin SMS Panel (Officials Only) */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-2xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <MessageSquareText className="w-4 h-4 text-emerald-700" />
              <h3 className="text-sm font-black text-slate-900 uppercase tracking-wider">
                SMS Gateway &amp; Recent Delivery Log (TextBee)
              </h3>
              <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                smsLogsData.sms_mode === 'textbee'
                  ? 'bg-emerald-100 text-emerald-800 border border-emerald-200'
                  : 'bg-amber-100 text-amber-900 border border-amber-200'
              }`}>
                Mode: {smsLogsData.sms_mode === 'textbee' ? 'TEXTBEE LIVE' : 'CONSOLE (SIMULATED)'}
              </span>
            </div>
            <p className="text-[11px] text-slate-500 mt-0.5">
              Min risk threshold: <strong>{smsLogsData.min_risk_level}</strong> • Showing up to 50 most recent SMS attempts
            </p>
          </div>

          <form onSubmit={handleSendTestSms} className="flex flex-wrap items-center gap-2">
            <input
              type="tel"
              value={testPhone}
              onChange={(e) => setTestPhone(e.target.value)}
              placeholder="+91 9876543210"
              aria-label="Test SMS phone number"
              className="px-3 py-1.5 bg-slate-50 border border-slate-300 rounded-lg text-xs text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-emerald-600 w-44"
              required
            />
            <button
              type="submit"
              disabled={isSendingTestSms}
              className="px-3.5 py-1.5 bg-slate-900 hover:bg-slate-800 disabled:opacity-60 text-white rounded-lg text-xs font-bold cursor-pointer"
            >
              {isSendingTestSms ? 'Sending...' : 'Send Test SMS'}
            </button>
          </form>
        </div>

        {testSmsResult && (
          <div className={`p-2.5 rounded-lg border text-xs flex items-center gap-2 ${
            testSmsResult.kind === 'success'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
              : testSmsResult.kind === 'info'
              ? 'bg-amber-50 border-amber-200 text-amber-900'
              : 'bg-red-50 border-red-200 text-red-900'
          }`}>
            {testSmsResult.kind === 'error' ? (
              <AlertCircle className="w-4 h-4 shrink-0" />
            ) : (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            )}
            <span>{testSmsResult.message}</span>
          </div>
        )}

        {smsLogsError && (
          <p role="alert" className="text-xs text-red-700">{smsLogsError}</p>
        )}

        {/* Registered SMS Subscribers + Direct Broadcast */}
        <div className="border border-slate-200 rounded-xl p-4 bg-slate-50/70 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Users className="w-4 h-4 text-blue-700" />
              <h4 className="text-xs font-black text-slate-900 uppercase tracking-wider">
                Registered Citizen Phone Numbers ({filteredOptedInRecipients.length} opted-in / {filteredRecipients.length} registered)
              </h4>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <select
                aria-label="Filter registered SMS recipients by district"
                value={recipientDistrictFilter}
                onChange={(e) => {
                  setRecipientDistrictFilter(e.target.value);
                  setSelectedRecipientIds([]);
                }}
                className="px-2.5 py-1 bg-white border border-slate-300 rounded-lg text-xs font-semibold text-slate-800 cursor-pointer"
              >
                <option value="ALL">All Districts</option>
                {districtOptions.map((d) => (
                  <option key={d} value={d}>{d}</option>
                ))}
              </select>
              {filteredOptedInRecipients.length > 0 && (
                <>
                  <button
                    type="button"
                    onClick={handleSelectAllOptedIn}
                    className="px-2.5 py-1 bg-white hover:bg-slate-100 border border-slate-300 rounded-lg text-[11px] font-bold text-slate-700 cursor-pointer"
                  >
                    Select All Opted-In
                  </button>
                  {selectedRecipientIds.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setSelectedRecipientIds([])}
                      className="px-2.5 py-1 bg-white hover:bg-slate-100 border border-slate-300 rounded-lg text-[11px] font-bold text-slate-600 cursor-pointer"
                    >
                      Clear ({selectedRecipientIds.length})
                    </button>
                  )}
                </>
              )}
            </div>
          </div>

          {recipientsError && (
            <div role="alert" className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs text-red-800">
              Could not load registered SMS recipients: {recipientsError}
            </div>
          )}

          <div className="overflow-x-auto bg-white border border-slate-200 rounded-lg max-h-56 overflow-y-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-100 border-b border-slate-200 text-slate-700 sticky top-0">
                <tr>
                  <th className="p-2 w-8"></th>
                  <th className="p-2">REGISTERED USER</th>
                  <th className="p-2">PHONE NUMBER</th>
                  <th className="p-2">DISTRICT</th>
                  <th className="p-2">SMS STATUS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {isLoadingRecipients ? (
                  <tr>
                    <td colSpan="5" className="p-3 text-center text-slate-500">Loading registered phone numbers...</td>
                  </tr>
                ) : filteredRecipients.length === 0 ? (
                  <tr>
                    <td colSpan="5" className="p-3 text-center text-slate-500 italic">
                      No registered users have saved a phone number{recipientDistrictFilter !== 'ALL' ? ` in ${recipientDistrictFilter}` : ''} yet.
                    </td>
                  </tr>
                ) : (
                  filteredRecipients.map((r) => {
                    const isChecked = selectedRecipientIds.includes(r.id);
                    return (
                      <tr key={r.id} className="hover:bg-slate-50">
                        <td className="p-2 text-center">
                          <input
                            type="checkbox"
                            disabled={!r.sms_opt_in}
                            checked={isChecked}
                            onChange={() => toggleRecipientSelection(r.id)}
                            aria-label={`Select ${r.full_name}`}
                            className="accent-emerald-600 cursor-pointer disabled:opacity-40"
                          />
                        </td>
                        <td className="p-2">
                          <span className="font-bold text-slate-900 block">{r.full_name}</span>
                          {r.email && <span className="text-[10px] text-slate-500">{r.email}</span>}
                        </td>
                        <td className="p-2 font-mono font-semibold text-slate-800">{r.phone_number}</td>
                        <td className="p-2 text-slate-700">{r.district || '—'}</td>
                        <td className="p-2">
                          <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                            r.sms_opt_in
                              ? 'bg-emerald-100 text-emerald-800'
                              : 'bg-slate-200 text-slate-600'
                          }`}>
                            {r.sms_opt_in ? 'OPTED IN' : 'OPTED OUT'}
                          </span>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>

          <form onSubmit={handleSendDirectSms} className="flex flex-col sm:flex-row gap-2">
            <input
              type="text"
              value={directSmsMessage}
              onChange={(e) => setDirectSmsMessage(e.target.value)}
              maxLength={480}
              placeholder="Write SMS alert message for registered citizens (e.g. Heavy rainfall warning for Chamoli — move to designated shelter. Call 1077.)"
              aria-label="Direct SMS message to registered users"
              className="flex-1 px-3 py-2 bg-white border border-slate-300 rounded-lg text-xs text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-600"
              required
            />
            <button
              type="submit"
              disabled={isSendingDirectSms || filteredOptedInRecipients.length === 0}
              className="px-4 py-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg text-xs font-bold flex items-center justify-center gap-1.5 cursor-pointer shrink-0"
            >
              <Send className="w-3.5 h-3.5" />
              <span>
                {isSendingDirectSms
                  ? 'Sending...'
                  : selectedRecipientIds.length > 0
                  ? `Send SMS to ${selectedRecipientIds.length} Selected`
                  : `Send SMS to ${filteredOptedInRecipients.length} Opted-In`}
              </span>
            </button>
          </form>

          {directSmsResult && (
            <div className={`p-2.5 rounded-lg border text-xs flex items-start gap-2 ${
              directSmsResult.kind === 'success'
                ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                : directSmsResult.kind === 'info'
                ? 'bg-amber-50 border-amber-200 text-amber-900'
                : 'bg-red-50 border-red-200 text-red-900'
            }`}>
              {directSmsResult.kind === 'error' ? (
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              ) : (
                <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              )}
              <span>{directSmsResult.message}</span>
            </div>
          )}
        </div>

        <div className="overflow-x-auto border border-slate-200 rounded-lg">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-100 border-b border-slate-200 text-slate-700">
              <tr>
                <th className="p-2.5">TIME (UTC)</th>
                <th className="p-2.5">RECIPIENT &amp; PHONE</th>
                <th className="p-2.5">AREA</th>
                <th className="p-2.5">RISK</th>
                <th className="p-2.5">STATUS</th>
                <th className="p-2.5">DETAIL</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {isLoadingSmsLogs ? (
                <tr>
                  <td colSpan="6" className="p-4 text-center text-slate-500">Loading SMS logs...</td>
                </tr>
              ) : (smsLogsData.logs || []).length === 0 ? (
                <tr>
                  <td colSpan="6" className="p-4 text-center text-slate-500 italic">No SMS alert attempts recorded yet.</td>
                </tr>
              ) : (
                smsLogsData.logs.map((row) => (
                  <tr key={row.id} className="hover:bg-slate-50">
                    <td className="p-2.5 whitespace-nowrap text-slate-600">
                      {new Date(
                        typeof row.sent_at === 'string' && !row.sent_at.endsWith('Z') && !row.sent_at.includes('+')
                          ? `${row.sent_at}Z`
                          : row.sent_at
                      ).toISOString().replace('T', ' ').slice(0, 19)}
                    </td>
                    <td className="p-2.5">
                      <span className="font-semibold text-slate-900 block">{row.recipient_name || '—'}</span>
                      <span className="font-mono text-[11px] text-slate-600">{row.phone_number || '—'}</span>
                    </td>
                    <td className="p-2.5 font-semibold text-slate-900 capitalize">{row.area}</td>
                    <td className="p-2.5 text-slate-700">{row.risk_level}</td>
                    <td className="p-2.5">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                        row.status === 'sent'
                          ? 'bg-emerald-100 text-emerald-800'
                          : row.status === 'console'
                          ? 'bg-amber-100 text-amber-800'
                          : 'bg-red-100 text-red-800'
                      }`}>
                        {row.status}
                      </span>
                    </td>
                    <td className="p-2.5 text-slate-600 max-w-xs truncate">{row.detail || '—'}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Dissemination Audit Log */}
      <DisseminationLog
        alerts={alerts}
        isLoading={isLoadingAlerts}
        error={alertsError}
        onRetry={refreshAlerts}
      />

      {/* Trigger Alert Modal */}
      {isTriggerModalOpen && selectedWard && (
        <TriggerAlertModal
          ward={selectedWard}
          registeredSmsCount={selectedWardOptedInCount}
          onClose={() => setIsTriggerModalOpen(false)}
          onConfirmTrigger={handleAlertTriggered}
        />
      )}
    </div>
  );
}
