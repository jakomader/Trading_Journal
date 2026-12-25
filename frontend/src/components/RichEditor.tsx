import Image from '@tiptap/extension-image'
import Placeholder from '@tiptap/extension-placeholder'
import TaskItem from '@tiptap/extension-task-item'
import TaskList from '@tiptap/extension-task-list'
import { EditorContent, useEditor, type Editor } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import {
  Bold,
  Code,
  Heading1,
  Heading2,
  Heading3,
  ImagePlus,
  Italic,
  Link as LinkIcon,
  List,
  ListChecks,
  ListOrdered,
  Quote,
  Redo2,
  Strikethrough,
  Undo2,
} from 'lucide-react'
import { useEffect, useRef, type ReactNode } from 'react'
import { api } from '../api'
import { useToast } from '../store'
import type { Media } from '../types'

async function uploadImage(file: File, noteId: number | null): Promise<string> {
  const formData = new FormData()
  formData.append('files', file)
  formData.append('kind', 'note')
  if (noteId) formData.append('note_id', String(noteId))
  const [media] = await api.post<Media[]>('/api/media/upload', formData)
  return media.url!
}

function Btn({
  on,
  onClick,
  title,
  children,
}: {
  on?: boolean
  onClick: () => void
  title: string
  children: ReactNode
}) {
  return (
    <button
      type="button"
      className={on ? 'on' : ''}
      onMouseDown={(e) => {
        e.preventDefault()
        onClick()
      }}
      title={title}
      aria-label={title}
    >
      {children}
    </button>
  )
}

function Toolbar({ editor, onImage }: { editor: Editor; onImage: () => void }) {
  const c = () => editor.chain().focus()
  return (
    <div className="toolbar">
      <Btn
        title="Заголовок 1"
        on={editor.isActive('heading', { level: 1 })}
        onClick={() => c().toggleHeading({ level: 1 }).run()}
      >
        <Heading1 size={16} />
      </Btn>
      <Btn
        title="Заголовок 2"
        on={editor.isActive('heading', { level: 2 })}
        onClick={() => c().toggleHeading({ level: 2 }).run()}
      >
        <Heading2 size={16} />
      </Btn>
      <Btn
        title="Заголовок 3"
        on={editor.isActive('heading', { level: 3 })}
        onClick={() => c().toggleHeading({ level: 3 }).run()}
      >
        <Heading3 size={16} />
      </Btn>
      <Btn
        title="Жирный (Ctrl+B)"
        on={editor.isActive('bold')}
        onClick={() => c().toggleBold().run()}
      >
        <Bold size={16} />
      </Btn>
      <Btn
        title="Курсив (Ctrl+I)"
        on={editor.isActive('italic')}
        onClick={() => c().toggleItalic().run()}
      >
        <Italic size={16} />
      </Btn>
      <Btn
        title="Зачёркнутый"
        on={editor.isActive('strike')}
        onClick={() => c().toggleStrike().run()}
      >
        <Strikethrough size={16} />
      </Btn>
      <Btn
        title="Список"
        on={editor.isActive('bulletList')}
        onClick={() => c().toggleBulletList().run()}
      >
        <List size={16} />
      </Btn>
      <Btn
        title="Нумерованный список"
        on={editor.isActive('orderedList')}
        onClick={() => c().toggleOrderedList().run()}
      >
        <ListOrdered size={16} />
      </Btn>
      <Btn
        title="Чек-лист"
        on={editor.isActive('taskList')}
        onClick={() => c().toggleTaskList().run()}
      >
        <ListChecks size={16} />
      </Btn>
      <Btn
        title="Цитата"
        on={editor.isActive('blockquote')}
        onClick={() => c().toggleBlockquote().run()}
      >
        <Quote size={16} />
      </Btn>
      <Btn title="Код" on={editor.isActive('code')} onClick={() => c().toggleCode().run()}>
        <Code size={16} />
      </Btn>
      <Btn
        title="Ссылка"
        on={editor.isActive('link')}
        onClick={() => {
          const prev = editor.getAttributes('link').href as string | undefined
          const url = prompt('Ссылка', prev ?? 'https://')
          if (url === null) return
          if (url === '') c().unsetLink().run()
          else c().extendMarkRange('link').setLink({ href: url }).run()
        }}
      >
        <LinkIcon size={16} />
      </Btn>
      <Btn title="Картинка (или Ctrl+V)" onClick={onImage}>
        <ImagePlus size={16} />
      </Btn>
      <span style={{ flex: 1 }} />
      <Btn title="Отменить" onClick={() => c().undo().run()}>
        <Undo2 size={16} />
      </Btn>
      <Btn title="Повторить" onClick={() => c().redo().run()}>
        <Redo2 size={16} />
      </Btn>
    </div>
  )
}

export default function RichEditor({
  value,
  onChange,
  noteId,
  placeholder = 'Пишите… Ctrl+V вставляет скриншот',
  onImageClick,
}: {
  value: string
  onChange: (html: string) => void
  noteId: number | null
  placeholder?: string
  onImageClick?: (src: string) => void
}) {
  const toast = useToast()
  const fileRef = useRef<HTMLInputElement>(null)
  const noteIdRef = useRef(noteId)
  noteIdRef.current = noteId

  const insertFiles = async (instance: Editor, files: File[], pos?: number) => {
    for (const f of files) {
      try {
        const src = await uploadImage(f, noteIdRef.current)
        const chain = instance.chain().focus()
        if (pos !== undefined) chain.insertContentAt(pos, { type: 'image', attrs: { src } }).run()
        else chain.setImage({ src }).run()
      } catch (err) {
        toast('error', (err as Error).message)
      }
    }
  }

  const editor = useEditor({
    extensions: [
      StarterKit.configure({ link: { openOnClick: false, autolink: true } }),
      TaskList,
      TaskItem.configure({ nested: true }),
      Image.configure({ inline: false }),
      Placeholder.configure({ placeholder }),
    ],
    content: value,
    onUpdate: ({ editor: instance }) => onChange(instance.getHTML()),
    editorProps: {
      handlePaste: (_view, event) => {
        const files = Array.from(event.clipboardData?.files ?? []).filter((f) =>
          f.type.startsWith('image/'),
        )
        if (!files.length || !editor) return false
        event.preventDefault()
        insertFiles(editor, files)
        return true
      },
      handleDrop: (view, event) => {
        const files = Array.from(event.dataTransfer?.files ?? []).filter((f) =>
          f.type.startsWith('image/'),
        )
        if (!files.length || !editor) return false
        event.preventDefault()
        const pos = view.posAtCoords({ left: event.clientX, top: event.clientY })?.pos
        insertFiles(editor, files, pos)
        return true
      },
      handleClickOn: (_view, _pos, node) => {
        if (node.type.name === 'image' && onImageClick) {
          onImageClick(node.attrs.src)
          return false
        }
        return false
      },
    },
  })

  // Внешняя смена содержимого (шаблон, загрузка заметки)
  useEffect(() => {
    if (editor && value !== editor.getHTML())
      editor.commands.setContent(value, { emitUpdate: false })
  }, [value, editor])

  if (!editor) return null
  return (
    <div className="editor">
      <Toolbar editor={editor} onImage={() => fileRef.current?.click()} />
      <EditorContent editor={editor} />
      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        multiple
        hidden
        onChange={(e) => {
          insertFiles(editor, Array.from(e.target.files ?? []))
          e.target.value = ''
        }}
      />
    </div>
  )
}
