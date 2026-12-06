import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { FileText, Layers, Plus, Upload } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { usePermissions } from '@/hooks/usePermissions';
import { apiClient } from '@/services/api-client';
import { ordersApi } from '@/services/sales.service';
import type { SalesResourceDie, SalesResourceDocument } from '@/types/sales.types';
import { historyError } from './ClientHistoryFiles';

export interface SalesOrderResourceSelection {
  documents: SalesResourceDocument[];
  dies: SalesResourceDie[];
  confirmed: boolean;
}

interface SalesOrderResourceSelectorProps {
  value: SalesOrderResourceSelection;
  onChange: (value: SalesOrderResourceSelection) => void;
  disabled?: boolean;
}

const generateDieCode = () => `DIE-${Date.now().toString(36).toUpperCase()}`;

export function SalesOrderResourceSelector({
  value,
  onChange,
  disabled = false,
}: SalesOrderResourceSelectorProps) {
  const { isAdmin } = usePermissions();

  // Docs & Design search state
  const [docInput, setDocInput] = useState('');
  const [docQuery, setDocQuery] = useState('');
  const [docOffset, setDocOffset] = useState(0);

  // Die search state
  const [dieInput, setDieInput] = useState('');
  const [dieQuery, setDieQuery] = useState('');
  const [dieOffset, setDieOffset] = useState(0);

  // Inline Admin Add Die modal state
  const [dieModalOpen, setDieModalOpen] = useState(false);
  const [dieBusy, setDieBusy] = useState(false);
  const [dieError, setDieError] = useState('');
  const dieSubmittingRef = useRef(false);
  const [newDie, setNewDie] = useState({
    code: generateDieCode(),
    description: '',
    id1: '',
    id2: '',
    length: '',
    raw_model: '',
    price: '0',
    glass_size: '',
  });

  // Inline Admin Upload Design modal state
  const [uploadModalOpen, setUploadModalOpen] = useState(false);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadMeta, setUploadMeta] = useState({
    title: '',
    category: 'Drawing',
    revision: 'A',
    reference: '',
  });

  useEffect(() => {
    const timer = setTimeout(() => {
      setDocQuery(docInput);
      setDocOffset(0);
    }, 300);
    return () => clearTimeout(timer);
  }, [docInput]);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDieQuery(dieInput);
      setDieOffset(0);
    }, 300);
    return () => clearTimeout(timer);
  }, [dieInput]);

  const docsQuery = useQuery({
    queryKey: ['sales-resource-documents', docQuery, docOffset],
    queryFn: () => ordersApi.searchResourceDocuments(docQuery, docOffset),
    retry: false,
  });

  const diesQuery = useQuery({
    queryKey: ['sales-resource-dies', dieQuery, dieOffset],
    queryFn: () => ordersApi.searchResourceDies(dieQuery, dieOffset),
    retry: false,
  });

  const toggleDocument = (doc: SalesResourceDocument) => {
    const exists = value.documents.some((item) => item.id === doc.id);
    const nextDocs = exists
      ? value.documents.filter((item) => item.id !== doc.id)
      : [...value.documents, doc];
    onChange({
      ...value,
      documents: nextDocs,
      confirmed: nextDocs.length === 0 ? false : value.confirmed,
    });
  };

  const toggleDie = (die: SalesResourceDie) => {
    const exists = value.dies.some((item) => item.id === die.id);
    const nextDies = exists
      ? value.dies.filter((item) => item.id !== die.id)
      : [...value.dies, die];
    onChange({
      ...value,
      dies: nextDies,
    });
  };

  const handleCreateDie = async () => {
    if (dieSubmittingRef.current) return;
    if (!newDie.code.trim() || !newDie.description.trim()) {
      setDieError('Code and description are required');
      return;
    }
    dieSubmittingRef.current = true;
    setDieBusy(true);
    setDieError('');
    try {
      const form = new FormData();
      form.append(
        'metadata',
        JSON.stringify({
          code: newDie.code.trim().toUpperCase(),
          description: newDie.description.trim(),
          id1: newDie.id1.trim() ? newDie.id1.trim() : null,
          id2: newDie.id2.trim() ? newDie.id2.trim() : null,
          length: newDie.length.trim() ? newDie.length.trim() : null,
          raw_model: newDie.raw_model.trim(),
          price: newDie.price.trim() || '0',
          glass_size: newDie.glass_size.trim(),
        })
      );
      const { data: created } = await apiClient.post<SalesResourceDie>('/dies', form);
      onChange({
        ...value,
        dies: [...value.dies.filter((d) => d.id !== created.id), created],
      });
      setDieModalOpen(false);
      setNewDie({
        code: generateDieCode(),
        description: '',
        id1: '',
        id2: '',
        length: '',
        raw_model: '',
        price: '0',
        glass_size: '',
      });
      void diesQuery.refetch();
    } catch (err) {
      setDieError(historyError(err));
    } finally {
      dieSubmittingRef.current = false;
      setDieBusy(false);
    }
  };

  const handleUploadDesign = async () => {
    if (!uploadFile) {
      setUploadError('Select a file to upload');
      return;
    }
    if (!uploadMeta.title.trim() || !uploadMeta.category.trim() || !uploadMeta.revision.trim()) {
      setUploadError('Title, category, and revision are required');
      return;
    }
    setUploadBusy(true);
    setUploadError('');
    try {
      const form = new FormData();
      form.append('file', uploadFile);
      form.append(
        'metadata',
        JSON.stringify({
          title: uploadMeta.title.trim(),
          category: uploadMeta.category.trim(),
          revision: uploadMeta.revision.trim(),
          reference: uploadMeta.reference.trim(),
        })
      );
      await apiClient.post('/design-library/files', form);
      setUploadModalOpen(false);
      setUploadFile(null);
      setUploadMeta({ title: '', category: 'Drawing', revision: 'A', reference: '' });
      setDocInput('');
      setDocQuery('');
      setDocOffset(0);
      await docsQuery.refetch();
    } catch (err) {
      setUploadError(historyError(err));
    } finally {
      setUploadBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Docs &amp; Design and Dies</CardTitle>
        <CardDescription>
          Optional. Link approved drawings/designs and dies to this sales order. Linked items are
          saved on the order and automatically carried over to any generated work orders.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <fieldset disabled={disabled} className="space-y-8">
          {/* ── Docs & Design Selection ──────────────────────────────────────── */}
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <FileText className="h-4 w-4 text-blue-600" />
                <h3 className="text-base font-semibold text-gray-900">Docs &amp; Design</h3>
              </div>
              {isAdmin() && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setUploadError('');
                    setUploadModalOpen(true);
                  }}
                >
                  <Upload className="mr-1.5 h-3.5 w-3.5" />
                  Upload Design
                </Button>
              )}
            </div>

            <Input
              aria-label="Search docs and design"
              placeholder="Search design title, document number, category, filename or reference…"
              value={docInput}
              onChange={(e) => setDocInput(e.target.value)}
            />

            {docsQuery.error && (
              <p role="alert" className="text-sm text-red-600">
                {historyError(docsQuery.error)}
              </p>
            )}
            {docsQuery.isPending && (
              <p className="text-sm text-gray-500">Loading Docs &amp; Design…</p>
            )}

            {!docsQuery.isPending && !docsQuery.error && docsQuery.data?.items.length === 0 && (
              <p className="rounded-lg border border-dashed px-4 py-3 text-sm text-gray-500">
                No approved Docs &amp; Design found matching your search.
              </p>
            )}

            <div className="max-h-56 overflow-auto space-y-2">
              {docsQuery.data?.items.map((doc) => {
                const checked = value.documents.some((item) => item.id === doc.id);
                return (
                  <label
                    key={doc.id}
                    className={`flex items-start gap-3 rounded-lg border p-3 text-sm cursor-pointer transition-colors ${
                      checked ? 'border-blue-500 bg-blue-50/50' : 'hover:bg-gray-50'
                    }`}
                  >
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={checked}
                      onChange={() => toggleDocument(doc)}
                    />
                    <div className="min-w-0 flex-1">
                      <div className="font-medium text-gray-900">
                        {doc.title}{' '}
                        <span className="text-xs font-normal text-gray-500">
                          · Rev {doc.revision}
                        </span>
                      </div>
                      <div className="text-xs text-gray-500 break-all">
                        {doc.category} · {doc.file_name}
                        {doc.reference ? ` · ${doc.reference}` : ''}
                      </div>
                    </div>
                  </label>
                );
              })}
            </div>

            {docsQuery.data && docsQuery.data.total > 0 && (
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={!docOffset}
                  onClick={() => setDocOffset(Math.max(0, docOffset - 30))}
                >
                  Previous
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={docOffset + 30 >= docsQuery.data.total}
                  onClick={() => setDocOffset(docOffset + 30)}
                >
                  More
                </Button>
                <span className="text-xs text-gray-500">
                  {docOffset + 1}–{Math.min(docOffset + 30, docsQuery.data.total)} of{' '}
                  {docsQuery.data.total}
                </span>
              </div>
            )}

            {value.documents.length > 0 && (
              <div className="space-y-3 rounded-lg border border-blue-200 bg-blue-50/40 p-3">
                <div className="flex flex-wrap gap-2">
                  {value.documents.map((doc) => (
                    <button
                      type="button"
                      key={doc.id}
                      className="rounded-md border border-blue-300 bg-white px-2.5 py-1 text-xs font-medium text-blue-800 hover:bg-blue-100"
                      onClick={() => toggleDocument(doc)}
                    >
                      {doc.title} (Rev {doc.revision}) ×
                    </button>
                  ))}
                </div>
                <label className="flex items-start gap-2 text-sm text-gray-800 cursor-pointer">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={value.confirmed}
                    onChange={(e) => onChange({ ...value, confirmed: e.target.checked })}
                  />
                  <span>
                    I confirm permission to use the selected Docs &amp; Design for this sales order
                    and any linked work orders. *
                  </span>
                </label>
              </div>
            )}
          </div>

          {/* ── Die Selection ────────────────────────────────────────────────── */}
          <div className="space-y-3 border-t pt-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <Layers className="h-4 w-4 text-slate-700" />
                <h3 className="text-base font-semibold text-gray-900">Die</h3>
              </div>
              {isAdmin() && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setDieError('');
                    setNewDie((curr) => ({ ...curr, code: generateDieCode() }));
                    setDieModalOpen(true);
                  }}
                >
                  <Plus className="mr-1.5 h-3.5 w-3.5" />
                  Add Die
                </Button>
              )}
            </div>

            <Input
              aria-label="Search sales order dies"
              placeholder="Search die code, description, ID1, ID2, length, raw model or glass size…"
              value={dieInput}
              onChange={(e) => setDieInput(e.target.value)}
            />

            {diesQuery.error && (
              <p role="alert" className="text-sm text-red-600">
                {historyError(diesQuery.error)}
              </p>
            )}
            {diesQuery.isPending && <p className="text-sm text-gray-500">Loading dies…</p>}

            {!diesQuery.isPending && !diesQuery.error && diesQuery.data?.items.length === 0 && (
              <p className="rounded-lg border border-dashed px-4 py-3 text-sm text-gray-500">
                No dies found matching your search.
              </p>
            )}

            <div className="max-h-56 overflow-auto space-y-2">
              {diesQuery.data?.items.map((die) => {
                const checked = value.dies.some((item) => item.id === die.id);
                return (
                  <label
                    key={die.id}
                    className={`flex items-start gap-3 rounded-lg border p-3 text-sm cursor-pointer transition-colors ${
                      checked ? 'border-blue-500 bg-blue-50/50' : 'hover:bg-gray-50'
                    }`}
                  >
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={checked}
                      onChange={() => toggleDie(die)}
                    />
                    <span className="min-w-0 flex-1">
                      <span className="font-medium text-gray-900">
                        {die.code} · {die.description}
                      </span>
                      <span className="block text-xs text-gray-500">
                        ID1 {die.id1 ?? '—'} · ID2 {die.id2 ?? '—'} · Length {die.length ?? '—'} ·
                        Raw {die.raw_model || '—'} · Glass {die.glass_size || '—'}
                      </span>
                    </span>
                  </label>
                );
              })}
            </div>

            {diesQuery.data && diesQuery.data.total > 0 && (
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={!dieOffset}
                  onClick={() => setDieOffset(Math.max(0, dieOffset - 30))}
                >
                  Previous
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={dieOffset + 30 >= diesQuery.data.total}
                  onClick={() => setDieOffset(dieOffset + 30)}
                >
                  More
                </Button>
                <span className="text-xs text-gray-500">
                  {dieOffset + 1}–{Math.min(dieOffset + 30, diesQuery.data.total)} of{' '}
                  {diesQuery.data.total}
                </span>
              </div>
            )}

            {value.dies.length > 0 && (
              <div className="flex flex-wrap gap-2 pt-1">
                {value.dies.map((die) => (
                  <button
                    type="button"
                    key={die.id}
                    className="rounded-md border border-slate-300 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-100"
                    onClick={() => toggleDie(die)}
                  >
                    {die.code} ×
                  </button>
                ))}
              </div>
            )}
          </div>
        </fieldset>
      </CardContent>

      {/* Admin Inline Add Die Dialog */}
      <Dialog open={dieModalOpen} onOpenChange={(open) => !dieBusy && setDieModalOpen(open)}>
        <DialogContent className="max-w-xl max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Add Die</DialogTitle>
            <DialogDescription>
              Saves a reusable die in Die Master and selects it for this sales order.
            </DialogDescription>
          </DialogHeader>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="text-sm space-y-1">
              Die Code *
              <Input
                maxLength={50}
                value={newDie.code}
                disabled={dieBusy}
                onChange={(e) => setNewDie({ ...newDie, code: e.target.value })}
              />
            </label>
            <label className="text-sm space-y-1">
              Glass Size
              <Input
                maxLength={100}
                value={newDie.glass_size}
                disabled={dieBusy}
                onChange={(e) => setNewDie({ ...newDie, glass_size: e.target.value })}
              />
            </label>
            <label className="text-sm space-y-1 sm:col-span-2">
              Description *
              <Input
                maxLength={1000}
                value={newDie.description}
                disabled={dieBusy}
                onChange={(e) => setNewDie({ ...newDie, description: e.target.value })}
              />
            </label>
            <label className="text-sm space-y-1">
              ID1
              <Input
                type="number"
                min="0"
                step="0.001"
                value={newDie.id1}
                disabled={dieBusy}
                onChange={(e) => setNewDie({ ...newDie, id1: e.target.value })}
              />
            </label>
            <label className="text-sm space-y-1">
              ID2
              <Input
                type="number"
                min="0"
                step="0.001"
                value={newDie.id2}
                disabled={dieBusy}
                onChange={(e) => setNewDie({ ...newDie, id2: e.target.value })}
              />
            </label>
            <label className="text-sm space-y-1">
              Length
              <Input
                type="number"
                min="0"
                step="0.001"
                value={newDie.length}
                disabled={dieBusy}
                onChange={(e) => setNewDie({ ...newDie, length: e.target.value })}
              />
            </label>
            <label className="text-sm space-y-1">
              Raw Model
              <Input
                maxLength={255}
                value={newDie.raw_model}
                disabled={dieBusy}
                onChange={(e) => setNewDie({ ...newDie, raw_model: e.target.value })}
              />
            </label>
            <label className="text-sm space-y-1">
              Price
              <Input
                type="number"
                min="0"
                step="0.01"
                value={newDie.price}
                disabled={dieBusy}
                onChange={(e) => setNewDie({ ...newDie, price: e.target.value })}
              />
            </label>
          </div>
          {dieError && (
            <p role="alert" className="text-sm text-red-600">
              {dieError}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={dieBusy}
              onClick={() => setDieModalOpen(false)}
            >
              Cancel
            </Button>
            <Button type="button" disabled={dieBusy} onClick={() => void handleCreateDie()}>
              {dieBusy ? 'Saving…' : 'Save Die'}
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      {/* Admin Inline Upload Design Dialog */}
      <Dialog open={uploadModalOpen} onOpenChange={(open) => !uploadBusy && setUploadModalOpen(open)}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Upload Docs &amp; Design</DialogTitle>
            <DialogDescription>
              Uploads an approved design to the Design Library so it can be selected here.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <label className="block text-sm space-y-1">
              File *
              <Input
                type="file"
                disabled={uploadBusy}
                onChange={(e) => {
                  const f = e.target.files?.[0] || null;
                  setUploadFile(f);
                  if (f && !uploadMeta.title) {
                    setUploadMeta((m) => ({ ...m, title: f.name.replace(/\.[^/.]+$/, '') }));
                  }
                }}
              />
            </label>
            <label className="block text-sm space-y-1">
              Title *
              <Input
                maxLength={255}
                value={uploadMeta.title}
                disabled={uploadBusy}
                onChange={(e) => setUploadMeta({ ...uploadMeta, title: e.target.value })}
              />
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label className="block text-sm space-y-1">
                Category *
                <Input
                  maxLength={50}
                  value={uploadMeta.category}
                  disabled={uploadBusy}
                  onChange={(e) => setUploadMeta({ ...uploadMeta, category: e.target.value })}
                />
              </label>
              <label className="block text-sm space-y-1">
                Revision *
                <Input
                  maxLength={20}
                  value={uploadMeta.revision}
                  disabled={uploadBusy}
                  onChange={(e) => setUploadMeta({ ...uploadMeta, revision: e.target.value })}
                />
              </label>
            </div>
            <label className="block text-sm space-y-1">
              Reference / Keywords
              <Input
                maxLength={700}
                value={uploadMeta.reference}
                disabled={uploadBusy}
                onChange={(e) => setUploadMeta({ ...uploadMeta, reference: e.target.value })}
              />
            </label>
            {uploadError && (
              <p role="alert" className="text-sm text-red-600">
                {uploadError}
              </p>
            )}
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                disabled={uploadBusy}
                onClick={() => setUploadModalOpen(false)}
              >
                Cancel
              </Button>
              <Button type="button" disabled={uploadBusy} onClick={() => void handleUploadDesign()}>
                {uploadBusy ? 'Uploading…' : 'Upload Design'}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
