# Каталог типов активити

42 типа, встретившихся в 31 боевом шаблоне. Список открытый: активити может
быть зарегистрирована REST-приложением (в выборке такая одна —
`rest_<хэш приложения>`). Не проверяй `Type` по белому списку.

Свойства `Title`, `EditorComment`, `Description` есть почти у всех и в таблице
опущены. `_DesMinimized` — состояние сворачивания блока в редакторе, на
исполнение не влияет.

## Структурные

Задают порядок и ветвление, полезной нагрузки не несут.

| Тип | Встреч | Ключевые свойства |
|---|---|---|
| `IfElseBranchActivity` | 984 | `propertyvariablecondition`, `mixedcondition`, `fieldcondition` |
| `SequenceActivity` | 832 |  |
| `IfElseActivity` | 450 | `_DesMinimized` |
| `EmptyBlockActivity` | 213 | `_DesMinimized` |
| `ParallelActivity` | 196 | `_DesMinimized` |
| `SetStateActivity` | 112 | `TargetStateName`, `CancelCurrentState` |
| `TerminateActivity` | 68 | `StateTitle`, `KillWorkflow`, `TerminateType` |
| `WhileActivity` | 40 | `propertyvariablecondition`, `_DesMinimized`, `fieldcondition` |
| `SequentialWorkflowActivity` | 28 | `Permission` |
| `StateActivity` | 25 | `Permission`, `PermissionMode`, `PermissionScope` |
| `StateInitializationActivity` | 25 |  |
| `SetStateTitleActivity` | 17 | `TargetStateTitle` |
| `StateMachineWorkflowActivity` | 3 | `Permission`, `InitialStateName` |
| `ForEachActivity` | 2 | `Variable`, `Object`, `_DesMinimized` |

## Данные и вычисления

| Тип | Встреч | Ключевые свойства |
|---|---|---|
| `SetVariableActivity` | 472 | `VariableValue` |
| `SetFieldActivity` | 358 | `FieldValue`, `MergeMultipleFields`, `ModifiedBy` |
| `LogActivity` | 169 | `Text`, `SetVariable` |
| `CodeActivity` | 43 | `ExecuteCode` |
| `GetUserInfoActivity` | 33 | `GetUser`, `UserFields` |
| `GetUserActivity` | 22 | `UserType`, `MaxLevel`, `UserParameter`, `ReserveUserParameter`, `SkipAbsent` |
| `AbsenceActivity` | 2 | `AbsenceName`, `AbsenceDesrc`, `AbsenceFrom`, `AbsenceTo`, `AbsenceState` |

## Взаимодействие с людьми

Создают задание пользователю и ждут ответа. Именно на них ссылаются
выражения вида `{=ИМЯ:GetUser}`, `{=ИМЯ:Comments}`, `{=ИМЯ:TaskId}`.

| Тип | Встреч | Ключевые свойства |
|---|---|---|
| `RequestInformationActivity` | 82 | `Users`, `Name`, `TaskButtonMessage`, `ShowComment`, `CommentLabelMessage` |
| `ReviewActivity` | 68 | `ApproveType`, `OverdueDate`, `Name`, `Parameters`, `StatusMessage` |
| `ApproveActivity` | 57 | `ApproveType`, `OverdueDate`, `ApproveMinPercent`, `ApproveWaitForAll`, `Name` |
| `DelayActivity` | 44 | `WriteToLog`, `TimeoutDuration`, `TimeoutDurationType`, `TimeoutTime` |
| `Task2Activity` | 21 | `Fields`, `HoldToClose`, `AsChildTask`, `CheckListItems`, `TimeEstimateHour` |
| `RequestInformationOptionalActivity` | 18 | `Users`, `Name`, `TaskButtonMessage`, `ShowComment`, `CommentRequired` |

## Уведомления

| Тип | Встреч | Ключевые свойства |
|---|---|---|
| `IMNotifyActivity` | 376 | `MessageSite`, `MessageOut`, `MessageType`, `MessageUserFrom`, `MessageUserTo` |
| `MailActivity` | 320 | `MailSubject`, `MailText`, `MailMessageType`, `MailCharset`, `DirrectMail` |
| `CrmTimelineCommentAdd` | 135 | `CommentText`, `CommentUser` |

## CRM, списки, диск, права

| Тип | Встреч | Ключевые свойства |
|---|---|---|
| `CrmSetObserverField` | 58 | `ActionOnObservers`, `Observers` |
| `DiskRemoveActivity` | 21 | `SourceId`, `DeletedBy` |
| `SetPermissionsActivity` | 14 | `Permission`, `Rewrite`, `SetMode`, `SetScope` |
| `DiskAddFolderActivity` | 9 | `EntityId`, `EntityType`, `FolderName`, `CreatedBy` |
| `UpdateListsDocumentActivity` | 8 | `Fields`, `DocumentType`, `ElementId` |
| `DiskUploadActivity` | 6 | `EntityId`, `EntityType`, `SourceFile`, `CreatedBy` |
| `DiskDetailActivity` | 4 | `SourceId` |
| `CreateListsDocumentActivity` | 3 | `Fields`, `DocumentType` |
| `GetListsDocumentActivity` | 2 | `DocumentType`, `ElementId`, `Fields`, `FieldsMap` |
| `rest_<хэш приложения>` | 1 | `SetStatusMessage`, `StatusMessage`, `UseSubscription`, `TimeoutDuration`, `TimeoutDurationType` |
| `CrmChangeStatusActivity` | 1 | `TargetStatus`, `ModifiedBy` |
| `CrmGetDynamicInfoActivity` | 1 | `DynamicTypeId`, `ReturnFields`, `OnlyDynamicEntities`, `DynamicFilterFields`, `DynamicEntityFields` |

## Условия в ветках

`IfElseBranchActivity` — ветка условия. Формат условия задаётся тем, какое
свойство присутствует, и схемы у них разные.

**`fieldcondition`** — по полям документа. Позиционный массив
`[поле, оператор, значение, joiner]`:

```json
"fieldcondition": {
  "0": {
    "0": "PROPERTY_DATA_VYKHODA",
    "1": "<",
    "2": "{{=workdateadd({=System:Date}, \"+2d\")}}",
    "3": "0"
  }
}
```

**`propertyvariablecondition`** — то же самое, но по переменным. Несколько
строк объединяются через `joiner` предыдущей:

```json
{
  "0": {"0": "CUSTOM_FLAG",  "1": "=", "2": "Y", "3": "0"},
  "1": {"0": "rassylka_otdela",  "1": "=", "2": "Y", "3": "1"}
}
```

**`mixedcondition`** — именованная схема, сравнение с результатом активити:

```json
{
  "0": {
    "object": "A59821_1869_36224_80804",
    "field": "GetUser",
    "operator": "!=",
    "value": "{=Variable:user}",
    "joiner": "0"
  }
}
```

Поле `object` — имя активити. Это ещё одно место, где живёт ссылка, которую
надо проверять на существование.

**`truecondition`** — ветка «иначе», значение просто строка `"1"`.

### Операторы

`!empty` (92), `=` (69), `<` (30), `!=` (22), `in` (6), `empty` (4),
`contain` (1). Список неполный — это то, что встретилось.

### Joiner

`"0"` — И, `"1"` — ИЛИ. Применяется к связке со следующей строкой.

## Практические заметки

**Ветвление.** 395 условий на две ветки, дальше редеет: по одному-пять случаев
на 3–8 веток и один на 10. Широкое ветвление почти всегда означает
маршрутизацию, собранную перечислением конкретных людей или отделов, — она
разваливается при любом кадровом изменении и первая просится на замену
вычислением.

**Обрыв процесса.** `TerminateActivity` останавливает процесс. Если он стоит
последней веткой в условии, а условия перечисляют конкретных людей, то любой
сотрудник вне списка попадает в эту ветку и процесс прекращается молча.
Внешне это выглядит как «заявка пропала». При разборе жалоб на исчезающие
заявки ищи `TerminateActivity` первым делом.

**Ожидание ответа.** `ApproveActivity`, `ReviewActivity`,
`RequestInformationActivity` останавливают ветку до действия пользователя.
У всех есть `Users`, `OverdueDate`, `TimeoutDuration`. Результат читается
через выражение по имени активити.

**`ApproveType` обязателен, и значение не угадывается.** У `ApproveActivity`
это свойство нельзя ни пропустить, ни заполнить наугад: загрузчик проверяет
его по списку и отклоняет шаблон целиком. Подтверждённое рабочее значение —
`"all"` (согласовать должны все). Буквенные сокращения вроде `"A"` не
принимаются. Проверено на живом портале перебором, в документации Битрикса
этого нет.

Минимальный рабочий узел согласования:

```json
{
  "Type": "ApproveActivity",
  "Name": "A10010_10010_10010_10010",
  "Activated": "Y",
  "Properties": {
    "Title": "Согласование заявки",
    "Users": ["{=Variable:approver}"],
    "ApproveType": "all",
    "Name": "Согласование заявки"
  }
}
```

Ключ `Name` внутри `Properties` — не то же самое, что `Name` узла: первое
это заголовок задачи, которую увидит человек, второе — идентификатор
активити внутри шаблона.

При сборке новых узлов ожидания порядок такой: сначала посмотреть на
существующий такой же узел в этом же шаблоне через `subtree` и повторить
набор свойств, и только если такого узла нет — собирать с нуля. Свойства
активити проверяются методом `ValidateProperties` каждого класса, снаружи
этот список недоступен, поэтому подбор вслепую стоит нескольких отклонённых
записей.

**PHP внутри.** `ExecuteCode` у `CodeActivity` — обычный PHP, выполняется на
сервере портала. В выборке встретилось объявление функции внутри блока с
вызовом ниже по тому же коду: работает, но при повторном проходе того же узла
в одном процессе это потенциальное повторное объявление. Не проверено.

**Копипаста.** Один и тот же блок кода на 4779 символов лежит идентичной
копией в четырёх шаблонах премий. Прежде чем править такой блок, проверь,
не размножен ли он по соседним процессам.
