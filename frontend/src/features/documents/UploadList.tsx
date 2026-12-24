import { Icon } from '../../components/Icon'
import { useUploads } from './uploads'

/** Files that are on their way, and those that could not be uploaded. */
export function UploadList() {
  const { uploads, dismiss } = useUploads()
  const current = uploads.find((upload) => !upload.problem)?.id
  return (
    <ul aria-label="Uploads" aria-live="polite" className={uploads.length ? 'mb-3 space-y-2' : ''}>
      {uploads.map(({ id, file, problem }) => (
        <li
          key={id}
          className={`flex items-center gap-3 rounded-[0.875rem] py-2.5 pr-2.5 pl-4 text-[0.9rem] ${problem ? 'bg-danger-tint' : 'bg-brand-tint'}`}
        >
          <Icon
            name={problem ? 'warning' : id === current ? 'spin' : 'clock'}
            className={`size-5 shrink-0 ${problem ? 'text-danger' : 'text-brand'} ${id === current ? 'motion-safe:animate-spin' : ''}`}
          />
          <p className="min-w-0 grow py-1 wrap-anywhere">
            <strong className="font-semibold">{file.name}</strong>{' '}
            <span className={problem ? 'text-danger' : 'text-quiet'}>
              {problem ?? (id === current ? 'Uploading…' : 'Waiting')}
            </span>
          </p>
          {problem && (
            <button
              type="button"
              aria-label={`Hide the message about ${file.name}`}
              onClick={() => dismiss(id)}
              className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-lg text-danger hover:bg-danger/10 focus-visible:outline-2 focus-visible:outline-danger"
            >
              <Icon name="close" className="size-4.5" />
            </button>
          )}
        </li>
      ))}
    </ul>
  )
}
