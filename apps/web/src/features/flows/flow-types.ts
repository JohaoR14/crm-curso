// --- Actions ---

export type NavigateAction = {
  name: 'navigate';
  next: { type: 'screen'; name: string };
  payload: Record<string, unknown>;
};

export type CompleteAction = {
  name: 'complete';
  payload: Record<string, unknown>;
};

export type DataExchangeAction = {
  name: 'data_exchange';
  payload: Record<string, unknown>;
};

export type UpdateDataAction = {
  name: 'update_data';
  payload: Record<string, unknown>;
};

export type OpenUrlAction = {
  name: 'open_url';
  url: string;
};

export type FlowAction = NavigateAction | CompleteAction | DataExchangeAction | UpdateDataAction | OpenUrlAction;

// --- Data source ---

export type DataSourceItem = {
  id: string;
  title: string;
  description?: string;
  metadata?: string;
  enabled?: boolean;
  image?: string;
  alt_text?: string;
  color?: string;
  'on-select-action'?: FlowAction;
  'on-unselect-action'?: FlowAction;
};

// --- Navigation list item ---

export type NavigationListItem = {
  id: string;
  'main-content': { title: string; description?: string; metadata?: string };
  end?: { title?: string; description?: string; metadata?: string };
  start?: { image: string; 'alt-text'?: string };
  badge?: string;
  tags?: string[];
  'on-click-action'?: FlowAction;
};

// --- Components ---

export type TextHeadingComponent = {
  type: 'TextHeading';
  text: string;
  visible?: boolean | string;
};

export type TextSubheadingComponent = {
  type: 'TextSubheading';
  text: string;
  visible?: boolean | string;
};

export type TextBodyComponent = {
  type: 'TextBody';
  text: string;
  'font-weight'?: 'bold' | 'italic' | 'bold_italic' | 'normal';
  strikethrough?: boolean;
  visible?: boolean | string;
  markdown?: boolean;
};

export type TextCaptionComponent = {
  type: 'TextCaption';
  text: string;
  'font-weight'?: 'bold' | 'italic' | 'bold_italic' | 'normal';
  strikethrough?: boolean;
  visible?: boolean | string;
};

export type RichTextComponent = {
  type: 'RichText';
  text: string | string[];
  visible?: boolean | string;
};

export type EmbeddedLinkComponent = {
  type: 'EmbeddedLink';
  text: string;
  'on-click-action': FlowAction;
  visible?: boolean | string;
};

export type TextInputComponent = {
  type: 'TextInput';
  name: string;
  label: string;
  'input-type'?: 'text' | 'number' | 'email' | 'password' | 'passcode' | 'phone';
  required?: boolean;
  'min-chars'?: number;
  'max-chars'?: number;
  'helper-text'?: string;
  pattern?: string;
  visible?: boolean | string;
  enabled?: boolean | string;
  'init-value'?: string;
  'error-message'?: string;
};

export type TextAreaComponent = {
  type: 'TextArea';
  name: string;
  label: string;
  required?: boolean;
  'max-length'?: number;
  'helper-text'?: string;
  visible?: boolean | string;
  enabled?: boolean | string;
  'init-value'?: string;
  'error-message'?: string;
};

export type DropdownComponent = {
  type: 'Dropdown';
  name: string;
  label: string;
  'data-source': DataSourceItem[];
  required?: boolean;
  enabled?: boolean | string;
  visible?: boolean | string;
  'on-select-action'?: FlowAction;
  'init-value'?: string;
  'error-message'?: string;
};

export type RadioButtonsGroupComponent = {
  type: 'RadioButtonsGroup';
  name: string;
  label: string;
  'data-source': DataSourceItem[];
  required?: boolean;
  enabled?: boolean | string;
  visible?: boolean | string;
  description?: string;
  'on-select-action'?: FlowAction;
  'init-value'?: string;
  'error-message'?: string;
};

export type CheckboxGroupComponent = {
  type: 'CheckboxGroup';
  name: string;
  label: string;
  'data-source': DataSourceItem[];
  required?: boolean;
  'min-selected-items'?: number;
  'max-selected-items'?: number;
  enabled?: boolean | string;
  visible?: boolean | string;
  description?: string;
  'on-select-action'?: FlowAction;
  'init-value'?: string[];
  'error-message'?: string;
};

export type DatePickerComponent = {
  type: 'DatePicker';
  name: string;
  label: string;
  required?: boolean;
  'min-date'?: string;
  'max-date'?: string;
  'unavailable-dates'?: string[];
  'helper-text'?: string;
  visible?: boolean | string;
  enabled?: boolean | string;
  'on-select-action'?: FlowAction;
  'init-value'?: string;
  'error-message'?: string;
};

export type OptInComponent = {
  type: 'OptIn';
  name: string;
  label: string;
  required?: boolean;
  visible?: boolean | string;
  'on-click-action'?: FlowAction;
  'init-value'?: boolean;
};

export type ImageComponent = {
  type: 'Image';
  src: string;
  width?: number;
  height?: number;
  'scale-type'?: 'cover' | 'contain';
  'aspect-ratio'?: number;
  'alt-text'?: string;
};

export type PhotoPickerComponent = {
  type: 'PhotoPicker';
  name: string;
  label: string;
  description?: string;
  'photo-source'?: 'camera_gallery' | 'camera' | 'gallery';
  'max-file-size-kb'?: number;
  'min-uploaded-photos'?: number;
  'max-uploaded-photos'?: number;
  enabled?: boolean | string;
  visible?: boolean | string;
  'error-message'?: string;
};

export type DocumentPickerComponent = {
  type: 'DocumentPicker';
  name: string;
  label: string;
  description?: string;
  'max-file-size-kb'?: number;
  'min-uploaded-documents'?: number;
  'max-uploaded-documents'?: number;
  'allowed-mime-types'?: string[];
  enabled?: boolean | string;
  visible?: boolean | string;
  'error-message'?: string;
};

export type CalendarPickerComponent = {
  type: 'CalendarPicker';
  name: string;
  label: string | { 'start-date': string; 'end-date': string };
  title?: string;
  description?: string;
  'helper-text'?: string;
  required?: boolean;
  visible?: boolean | string;
  enabled?: boolean | string;
  mode?: 'single' | 'range';
  'min-date'?: string;
  'max-date'?: string;
  'unavailable-dates'?: string[];
  'include-days'?: string[];
  'min-days'?: number;
  'max-days'?: number;
  'on-select-action'?: FlowAction;
  'init-value'?: string;
  'error-message'?: string;
};

export type ImageCarouselComponent = {
  type: 'ImageCarousel';
  images: { src: string; 'alt-text': string }[];
  'aspect-ratio'?: '4:3' | '16:9';
  'scale-type'?: 'contain' | 'cover';
};

export type ChipsSelectorComponent = {
  type: 'ChipsSelector';
  name: string;
  label: string;
  'data-source': DataSourceItem[];
  description?: string;
  required?: boolean;
  enabled?: boolean | string;
  visible?: boolean | string;
  'min-selected-items'?: number;
  'max-selected-items'?: number;
  'init-value'?: string[];
  'error-message'?: string;
};

export type FooterComponent = {
  type: 'Footer';
  label: string;
  'on-click-action': FlowAction;
  'left-caption'?: string;
  'center-caption'?: string;
  'right-caption'?: string;
  enabled?: boolean | string;
};

export type NavigationListComponent = {
  type: 'NavigationList';
  name: string;
  'list-items': NavigationListItem[];
  label?: string;
  description?: string;
  'media-size'?: 'regular' | 'large';
  'on-click-action'?: FlowAction;
};

export type FormComponent = {
  type: 'Form';
  name: string;
  children: FlowComponentNode[];
  'init-values'?: Record<string, unknown>;
  'error-messages'?: Record<string, string>;
};

export type IfComponent = {
  type: 'If';
  condition: string;
  then: FlowComponentNode[];
  else?: FlowComponentNode[];
};

export type SwitchComponent = {
  type: 'Switch';
  value: string;
  cases: Record<string, FlowComponentNode[]>;
};

export type FlowComponentNode =
  | TextHeadingComponent
  | TextSubheadingComponent
  | TextBodyComponent
  | TextCaptionComponent
  | RichTextComponent
  | EmbeddedLinkComponent
  | TextInputComponent
  | TextAreaComponent
  | DropdownComponent
  | RadioButtonsGroupComponent
  | CheckboxGroupComponent
  | DatePickerComponent
  | OptInComponent
  | ImageComponent
  | PhotoPickerComponent
  | DocumentPickerComponent
  | FooterComponent
  | NavigationListComponent
  | FormComponent
  | IfComponent
  | SwitchComponent
  | CalendarPickerComponent
  | ImageCarouselComponent
  | ChipsSelectorComponent;

// --- Screen & Flow JSON ---

export type ScreenDataField = {
  type: 'string' | 'number' | 'boolean' | 'object' | 'array';
  __example__: unknown;
};

export type FlowScreen = {
  id: string;
  title?: string;
  terminal?: boolean;
  success?: boolean;
  data?: Record<string, ScreenDataField>;
  layout: {
    type: 'SingleColumnLayout';
    children: FlowComponentNode[];
  };
  refresh_on_back?: boolean;
};

export type FlowJSON = {
  version: string;
  screens: FlowScreen[];
  data_api_version?: string;
  data_channel_uri?: string;
  routing_model?: Record<string, string[]>;
};

// --- Component catalog ---

export type ComponentCategory = 'display' | 'input' | 'media' | 'navigation' | 'layout';

export type CatalogEntry = {
  type: string;
  category: ComponentCategory;
  label: string;
  icon: string;
  description: string;
  childrenAllowed: boolean;
  maxPerScreen: number | null;
  defaults: () => FlowComponentNode;
};

export const COMPONENT_CATALOG: CatalogEntry[] = [
  // --- Display ---
  {
    type: 'TextHeading',
    category: 'display',
    label: 'Título',
    icon: 'H',
    description: 'Texto grande y en negrita (máx 80 car.)',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({ type: 'TextHeading', text: 'Título' }),
  },
  {
    type: 'TextSubheading',
    category: 'display',
    label: 'Subtítulo',
    icon: 'h',
    description: 'Texto mediano en negrita (máx 80 car.)',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({ type: 'TextSubheading', text: 'Subtítulo' }),
  },
  {
    type: 'TextBody',
    category: 'display',
    label: 'Texto',
    icon: 'T',
    description: 'Párrafo de texto (máx 4096 car.)',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({ type: 'TextBody', text: 'Escribe tu texto aquí.' }),
  },
  {
    type: 'TextCaption',
    category: 'display',
    label: 'Caption',
    icon: 'c',
    description: 'Texto pequeño auxiliar (máx 409 car.)',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({ type: 'TextCaption', text: 'Texto auxiliar' }),
  },
  {
    type: 'RichText',
    category: 'display',
    label: 'Texto enriquecido',
    icon: 'R',
    description: 'Markdown: negritas, listas, enlaces, tablas (v5.1+)',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({ type: 'RichText', text: '**Texto** con _formato_' }),
  },
  {
    type: 'EmbeddedLink',
    category: 'display',
    label: 'Enlace',
    icon: '🔗',
    description: 'Enlace que navega o abre URL (máx 2/pantalla)',
    childrenAllowed: false,
    maxPerScreen: 2,
    defaults: () => ({
      type: 'EmbeddedLink',
      text: 'Ver más',
      'on-click-action': { name: 'navigate' as const, next: { type: 'screen' as const, name: 'NEXT' }, payload: {} },
    }),
  },

  // --- Input ---
  {
    type: 'TextInput',
    category: 'input',
    label: 'Campo de texto',
    icon: '✏️',
    description: 'Entrada de una línea (texto, número, email, teléfono, contraseña)',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({ type: 'TextInput', name: 'campo', label: 'Campo', 'input-type': 'text' as const }),
  },
  {
    type: 'TextArea',
    category: 'input',
    label: 'Área de texto',
    icon: '📝',
    description: 'Entrada multilínea (máx 600 car. por defecto)',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({ type: 'TextArea', name: 'comentario', label: 'Comentario' }),
  },
  {
    type: 'Dropdown',
    category: 'input',
    label: 'Selector',
    icon: '▾',
    description: 'Lista desplegable (hasta 200 opciones)',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({
      type: 'Dropdown',
      name: 'opcion',
      label: 'Selecciona',
      'data-source': [
        { id: 'op1', title: 'Opción 1' },
        { id: 'op2', title: 'Opción 2' },
      ],
    }),
  },
  {
    type: 'RadioButtonsGroup',
    category: 'input',
    label: 'Botones de opción',
    icon: '⊙',
    description: 'Selección única entre opciones visibles (máx 20)',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({
      type: 'RadioButtonsGroup',
      name: 'eleccion',
      label: 'Elige una',
      'data-source': [
        { id: 'op1', title: 'Opción 1' },
        { id: 'op2', title: 'Opción 2' },
      ],
    }),
  },
  {
    type: 'CheckboxGroup',
    category: 'input',
    label: 'Casillas',
    icon: '☑',
    description: 'Selección múltiple (máx 20 opciones)',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({
      type: 'CheckboxGroup',
      name: 'opciones',
      label: 'Selecciona',
      'data-source': [
        { id: 'op1', title: 'Opción 1' },
        { id: 'op2', title: 'Opción 2' },
      ],
    }),
  },
  {
    type: 'DatePicker',
    category: 'input',
    label: 'Selector de fecha',
    icon: '📅',
    description: 'Selector de fecha con calendario',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({ type: 'DatePicker', name: 'fecha', label: 'Fecha' }),
  },
  {
    type: 'OptIn',
    category: 'input',
    label: 'Aceptación',
    icon: '✓',
    description: 'Casilla de aceptación/términos (máx 5/pantalla)',
    childrenAllowed: false,
    maxPerScreen: 5,
    defaults: () => ({ type: 'OptIn', name: 'acepto', label: 'Acepto los términos y condiciones' }),
  },

  // --- Media ---
  {
    type: 'Image',
    category: 'media',
    label: 'Imagen',
    icon: '🖼',
    description: 'Imagen base64 JPEG/PNG (máx 3/pantalla, 300KB recom.)',
    childrenAllowed: false,
    maxPerScreen: 3,
    defaults: () => ({ type: 'Image', src: '', 'alt-text': 'Imagen' }),
  },
  {
    type: 'PhotoPicker',
    category: 'media',
    label: 'Selector de foto',
    icon: '📷',
    description: 'Permite al usuario subir fotos (v4.0+, 1/pantalla)',
    childrenAllowed: false,
    maxPerScreen: 1,
    defaults: () => ({ type: 'PhotoPicker', name: 'fotos', label: 'Sube tus fotos' }),
  },
  {
    type: 'DocumentPicker',
    category: 'media',
    label: 'Selector de documento',
    icon: '📄',
    description: 'Permite al usuario subir documentos (v4.0+, 1/pantalla)',
    childrenAllowed: false,
    maxPerScreen: 1,
    defaults: () => ({ type: 'DocumentPicker', name: 'documentos', label: 'Sube tus documentos' }),
  },

  // --- Navigation ---
  {
    type: 'Footer',
    category: 'navigation',
    label: 'Botón de acción',
    icon: '⬇',
    description: 'Botón principal: navegar, completar o enviar datos (1/pantalla)',
    childrenAllowed: false,
    maxPerScreen: 1,
    defaults: () => ({
      type: 'Footer',
      label: 'Continuar',
      'on-click-action': { name: 'complete' as const, payload: {} },
    }),
  },
  {
    type: 'NavigationList',
    category: 'navigation',
    label: 'Lista de navegación',
    icon: '☰',
    description: 'Lista de opciones que navegan a otras pantallas (v6.2+, máx 2/pantalla)',
    childrenAllowed: false,
    maxPerScreen: 2,
    defaults: () => ({
      type: 'NavigationList',
      name: 'menu',
      'list-items': [
        {
          id: 'item1',
          'main-content': { title: 'Opción 1' },
          'on-click-action': { name: 'navigate' as const, next: { type: 'screen' as const, name: 'SCREEN_1' }, payload: {} },
        },
        {
          id: 'item2',
          'main-content': { title: 'Opción 2' },
          'on-click-action': { name: 'navigate' as const, next: { type: 'screen' as const, name: 'SCREEN_2' }, payload: {} },
        },
      ],
    }),
  },

  {
    type: 'CalendarPicker',
    category: 'input',
    label: 'Calendario',
    icon: '🗓',
    description: 'Selector de fecha con calendario visual, modo simple o rango (v6.1+)',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({ type: 'CalendarPicker', name: 'fecha', label: 'Selecciona fecha', mode: 'single' }) as CalendarPickerComponent,
  },
  {
    type: 'ChipsSelector',
    category: 'input',
    label: 'Chips',
    icon: '🏷',
    description: 'Chips seleccionables tipo tags, multiselección (v6.3+, 2-20 opciones)',
    childrenAllowed: false,
    maxPerScreen: null,
    defaults: () => ({
      type: 'ChipsSelector',
      name: 'tags',
      label: 'Selecciona',
      'data-source': [
        { id: 'tag1', title: 'Tag 1' },
        { id: 'tag2', title: 'Tag 2' },
        { id: 'tag3', title: 'Tag 3' },
      ],
    }) as ChipsSelectorComponent,
  },

  // --- Media ---  (ImageCarousel added)
  {
    type: 'ImageCarousel',
    category: 'media',
    label: 'Carrusel de imágenes',
    icon: '🎠',
    description: 'Carrusel deslizable de hasta 3 imágenes (v7.1+, máx 2/pantalla)',
    childrenAllowed: false,
    maxPerScreen: 2,
    defaults: () => ({
      type: 'ImageCarousel',
      images: [
        { src: '', 'alt-text': 'Imagen 1' },
        { src: '', 'alt-text': 'Imagen 2' },
      ],
      'aspect-ratio': '4:3',
    }) as ImageCarouselComponent,
  },

  // --- Layout / Condicional ---
  {
    type: 'If',
    category: 'layout',
    label: 'Condicional (If)',
    icon: '❓',
    description: 'Muestra componentes según una condición (v4.0+, anidable 3 niveles)',
    childrenAllowed: true,
    maxPerScreen: null,
    defaults: () => ({
      type: 'If',
      condition: '${data.campo} == "valor"',
      then: [{ type: 'TextBody', text: 'Condición verdadera' }],
      else: [{ type: 'TextBody', text: 'Condición falsa' }],
    }) as IfComponent,
  },
  {
    type: 'Switch',
    category: 'layout',
    label: 'Switch',
    icon: '🔀',
    description: 'Muestra componentes según el valor de un campo (v4.0+)',
    childrenAllowed: true,
    maxPerScreen: null,
    defaults: () => ({
      type: 'Switch',
      value: '${data.tipo}',
      cases: {
        opcion_1: [{ type: 'TextBody', text: 'Caso 1' }],
        opcion_2: [{ type: 'TextBody', text: 'Caso 2' }],
      },
    }) as SwitchComponent,
  },

  // --- Layout ---
  {
    type: 'Form',
    category: 'layout',
    label: 'Formulario',
    icon: '📋',
    description: 'Agrupa campos de entrada; sus valores se referencian con ${form.nombre}',
    childrenAllowed: true,
    maxPerScreen: null,
    defaults: () => ({ type: 'Form', name: 'form', children: [] }),
  },
];

export const CATALOG_BY_TYPE: Record<string, CatalogEntry> = Object.fromEntries(
  COMPONENT_CATALOG.map((c) => [c.type, c])
);

export const CATEGORY_LABELS: Record<ComponentCategory, string> = {
  display: 'Visualización',
  input: 'Entrada',
  media: 'Media',
  navigation: 'Navegación',
  layout: 'Estructura',
};

export const CATEGORY_ORDER: ComponentCategory[] = ['navigation', 'display', 'input', 'layout', 'media'];
