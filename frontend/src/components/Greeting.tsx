import { useProfile } from '../profile'

/** Приветствие по времени суток. */
export default function Greeting() {
  const { data } = useProfile()
  const hour = new Date().getHours()
  const text =
    hour < 5
      ? 'Доброй ночи'
      : hour < 12
        ? 'Доброе утро'
        : hour < 18
          ? 'Добрый день'
          : 'Добрый вечер'
  return <p className="land-hello">{data?.name ? `${text}, ${data.name}` : text}</p>
}
