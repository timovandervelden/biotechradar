/* Wacht op een achtergrondtaak van de server (tabel background_jobs). Geeft het resultaat, of gooit de fout van de taak.
   onProgress krijgt de taak zolang zij loopt. */
window.wachtOpTaak = async (api, jobId, onProgress = () => {}) => {
  for (;;) {
    const job = await api(`/api/research/jobs/${encodeURIComponent(jobId)}`);
    if (job.status === 'succeeded') return job.result;
    if (job.status === 'failed') throw new Error(job.error || 'De verwerking is mislukt.');
    onProgress(job);
    await new Promise(resolve => setTimeout(resolve, 1500));
  }
};
