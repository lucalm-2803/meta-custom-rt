#define _GNU_SOURCE
#include <errno.h>
#include <inttypes.h>
#include <malloc.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

/* ===================== Configurações da Aplicação ===================== */
#define CORE_TELEMETRY          0
#define CORE_RT                 1
#define RT_PRIORITY             80              /* 1 a 99 (evite 99 para não travar kthreads críticas) */
#define RT_PERIOD_NS            1000000LL       /* 1 ms (1 kHz) */
#define RT_STACK_SIZE_BYTES     (256 * 1024)    /* 256 KB de stack dedicada */
#define RT_STACK_PREFAULT_BYTES (64 * 1024)     /* 64 KB pré-alocados antes do loop */

#define RING_CAPACITY           1024            /* Obrigatório ser potência de 2 */
#define RING_MASK               (RING_CAPACITY - 1)
#define CACHE_LINE_SIZE         64              /* Evita false sharing entre Core 0 e Core 1 */

/* ===================== Estruturas de Dados ===================== */
typedef struct {
    uint64_t seq;
    int64_t  timestamp_ns;
    int64_t  wakeup_jitter_ns;
    int64_t  exec_time_ns;
    uint32_t dropped_total;
    uint32_t overruns_total;
    float    sensor_value;
    float    control_output;
} telemetry_sample_t;

/*
 * Ring Buffer Single-Producer / Single-Consumer (SPSC) lock-free.
 * - head: modificado apenas pelo Core 1 (produtor)
 * - tail: modificado apenas pelo Core 0 (consumidor)
 * - índices monotônicos (unsigned) permitem usar 100% da capacidade
 */
typedef struct {
    _Alignas(CACHE_LINE_SIZE) atomic_size_t head;
    _Alignas(CACHE_LINE_SIZE) atomic_size_t tail;
    _Alignas(CACHE_LINE_SIZE) telemetry_sample_t buffer[RING_CAPACITY];
} spsc_ring_t;

static spsc_ring_t g_ring;
static volatile sig_atomic_t g_stop = 0;

/* ===================== Tratamento de Sinais ===================== */
static void signal_handler(int signo) {
    (void)signo;
    g_stop = 1;
}

/* ===================== Helpers de Tempo (Seguro em ARM 32-bit) ===================== */
static inline int64_t ts_to_ns(const struct timespec *ts) {
    return (int64_t)ts->tv_sec * 1000000000LL + (int64_t)ts->tv_nsec;
}

static inline void ts_add_ns(struct timespec *ts, int64_t ns) {
    ts->tv_nsec += (long)(ns % 1000000000LL);
    ts->tv_sec  += (time_t)(ns / 1000000000LL);
    if (ts->tv_nsec >= 1000000000L) {
        ts->tv_nsec -= 1000000000L;
        ts->tv_sec  += 1;
    }
}

/* ===================== Operações do Ring Buffer Lock-Free ===================== */
static void spsc_init(spsc_ring_t *rb) {
    atomic_init(&rb->head, 0);
    atomic_init(&rb->tail, 0);
}

static inline bool spsc_push(spsc_ring_t *rb, const telemetry_sample_t *item) {
    size_t head = atomic_load_explicit(&rb->head, memory_order_relaxed);
    size_t tail = atomic_load_explicit(&rb->tail, memory_order_acquire);

    if ((head - tail) >= RING_CAPACITY) {
        return false; /* Buffer cheio: produtor nunca bloqueia */
    }

    rb->buffer[head & RING_MASK] = *item;

    /* Barreira release garante que a escrita no buffer fique visível antes do head avançar */
    atomic_store_explicit(&rb->head, head + 1, memory_order_release);
    return true;
}

static inline bool spsc_pop(spsc_ring_t *rb, telemetry_sample_t *out) {
    size_t tail = atomic_load_explicit(&rb->tail, memory_order_relaxed);
    size_t head = atomic_load_explicit(&rb->head, memory_order_acquire);

    if (head == tail) {
        return false; /* Buffer vazio */
    }

    *out = rb->buffer[tail & RING_MASK];

    /* Barreira release garante que a leitura termine antes de liberar o slot */
    atomic_store_explicit(&rb->tail, tail + 1, memory_order_release);
    return true;
}

/* ===================== Pré-aquecimento de Stack ===================== */
static void prefault_stack(void) {
    unsigned char dummy[RT_STACK_PREFAULT_BYTES];
    memset(dummy, 0, sizeof(dummy));
    /* Impede que o otimizador (-O2) remova o memset */
    __asm__ volatile("" : : "r"(dummy) : "memory");
}

/* ===================== Lógica de Controle (Substituir pela real) ===================== */
static inline float run_control_step(uint64_t seq, float *sensor_out) {
    /*
     * COLOQUE AQUI A LEITURA DE SENSORES E O ALGORITMO DE CONTROLE.
     * Regras estritas: sem malloc/free, sem printf, sem I/O bloqueante.
     */
    float sensor = (float)(seq % 1000) * 0.001f;
    float setpoint = 0.500f;
    float kp = 1.8f;

    *sensor_out = sensor;
    return kp * (setpoint - sensor);
}

/* ===================== Thread Tempo Real (Core 1) ===================== */
static void *rt_thread_fn(void *arg) {
    (void)arg;

    /* Força o mapeamento físico das páginas de stack desta thread */
    prefault_stack();

    struct timespec next_wakeup;
    struct timespec now;
    struct timespec end_work;

    clock_gettime(CLOCK_MONOTONIC, &next_wakeup);
    ts_add_ns(&next_wakeup, RT_PERIOD_NS);

    uint64_t seq = 0;
    uint32_t dropped = 0;
    uint32_t overruns = 0;

    while (!g_stop) {
        int ret = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &next_wakeup, NULL);
        if (ret != 0) {
            if (ret == EINTR) {
                continue; /* Sinal recebido; reavalia g_stop */
            }
            break;
        }

        clock_gettime(CLOCK_MONOTONIC, &now);
        int64_t target_ns = ts_to_ns(&next_wakeup);
        int64_t actual_ns = ts_to_ns(&now);
        int64_t wakeup_jitter_ns = actual_ns - target_ns;

        /* Execução da malha determinística */
        float sensor_val = 0.0f;
        float control_out = run_control_step(seq, &sensor_val);

        clock_gettime(CLOCK_MONOTONIC, &end_work);
        int64_t exec_time_ns = ts_to_ns(&end_work) - actual_ns;

        /* Verifica perda de deadline (overrun) */
        if (wakeup_jitter_ns > RT_PERIOD_NS || exec_time_ns > RT_PERIOD_NS) {
            overruns++;
            /* Ressincroniza a base de tempo para evitar rajada de compensação */
            next_wakeup = end_work;
        }

        telemetry_sample_t sample = {
            .seq              = seq++,
            .timestamp_ns     = actual_ns,
            .wakeup_jitter_ns = wakeup_jitter_ns,
            .exec_time_ns     = exec_time_ns,
            .dropped_total    = dropped,
            .overruns_total   = overruns,
            .sensor_value     = sensor_val,
            .control_output   = control_out,
        };

        if (!spsc_push(&g_ring, &sample)) {
            dropped++;
        }

        ts_add_ns(&next_wakeup, RT_PERIOD_NS);
    }

    return NULL;
}

/* ===================== Thread de Telemetria (Core 0) ===================== */
static void *telemetry_thread_fn(void *arg) {
    (void)arg;

    telemetry_sample_t sample;
    uint64_t window_count = 0;
    int64_t min_jitter_ns = INT64_MAX;
    int64_t max_jitter_ns = INT64_MIN;
    int64_t sum_jitter_ns = 0;
    int64_t max_exec_ns   = 0;

    const struct timespec poll_sleep = { .tv_sec = 0, .tv_nsec = 10000000L }; /* 10 ms */

    while (!g_stop) {
        bool got_data = false;

        while (spsc_pop(&g_ring, &sample)) {
            got_data = true;
            window_count++;

            if (sample.wakeup_jitter_ns < min_jitter_ns) min_jitter_ns = sample.wakeup_jitter_ns;
            if (sample.wakeup_jitter_ns > max_jitter_ns) max_jitter_ns = sample.wakeup_jitter_ns;
            if (sample.exec_time_ns > max_exec_ns)       max_exec_ns   = sample.exec_time_ns;
            sum_jitter_ns += sample.wakeup_jitter_ns;

            /* Relatório periódico a cada 1000 amostras (~1 s com período de 1 ms) */
            if (window_count >= 1000) {
                int64_t avg_jitter_ns = sum_jitter_ns / (int64_t)window_count;

                /* Aqui você também pode enviar via socket/MQTT ou gravar em arquivo */
                printf("[Core 0] seq=%" PRIu64
                       " | jitter(us) min=%.1f avg=%.1f max=%.1f"
                       " | exec_max=%.1f us"
                       " | drops=%" PRIu32 " overruns=%" PRIu32
                       " | u=%.3f\n",
                       sample.seq,
                       (double)min_jitter_ns / 1000.0,
                       (double)avg_jitter_ns / 1000.0,
                       (double)max_jitter_ns / 1000.0,
                       (double)max_exec_ns   / 1000.0,
                       sample.dropped_total,
                       sample.overruns_total,
                       sample.control_output);
                fflush(stdout);

                window_count  = 0;
                min_jitter_ns = INT64_MAX;
                max_jitter_ns = INT64_MIN;
                sum_jitter_ns = 0;
                max_exec_ns   = 0;
            }
        }

        if (!got_data) {
            nanosleep(&poll_sleep, NULL);
        }
    }

    /* Drena amostras restantes antes de encerrar */
    uint64_t flushed = 0;
    while (spsc_pop(&g_ring, &sample)) {
        flushed++;
    }
    printf("[Core 0] Encerrando. Amostras drenadas no shutdown: %" PRIu64 "\n", flushed);

    return NULL;
}

/* ===================== Função Principal ===================== */
int main(void) {
    /* 1. Configura tratamento limpo para Ctrl+C (SIGINT) e systemd stop (SIGTERM) */
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = signal_handler;
    sigaction(SIGINT,  &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);

    /* 2. Fixa a thread main no Core 0 antes de qualquer outra ação */
    cpu_set_t main_cpuset;
    CPU_ZERO(&main_cpuset);
    CPU_SET(CORE_TELEMETRY, &main_cpuset);
    if (sched_setaffinity(0, sizeof(main_cpuset), &main_cpuset) != 0) {
        perror("Aviso: falha ao fixar main no Core 0");
    }

    /* 3. Evita devolução de páginas de heap ao kernel (glibc) */
#ifdef __GLIBC__
    mallopt(M_TRIM_THRESHOLD, -1);
    mallopt(M_MMAP_MAX, 0);
#endif

    /* 4. Trava toda a memória presente e futura na RAM (zero page faults) */
    if (mlockall(MCL_CURRENT | MCL_FUTURE) != 0) {
        perror("Erro em mlockall (execute como root ou configure LimitMEMLOCK=infinity)");
        return EXIT_FAILURE;
    }

    spsc_init(&g_ring);

    /* 5. Cria a thread de Telemetria já nascendo no Core 0 (SCHED_OTHER) */
    pthread_t tel_thread;
    pthread_attr_t tel_attr;
    cpu_set_t tel_cpuset;

    CPU_ZERO(&tel_cpuset);
    CPU_SET(CORE_TELEMETRY, &tel_cpuset);

    pthread_attr_init(&tel_attr);
    pthread_attr_setaffinity_np(&tel_attr, sizeof(tel_cpuset), &tel_cpuset);

    int err = pthread_create(&tel_thread, &tel_attr, telemetry_thread_fn, NULL);
    pthread_attr_destroy(&tel_attr);
    if (err != 0) {
        fprintf(stderr, "Erro ao criar thread de telemetria: %s\n", strerror(err));
        return EXIT_FAILURE;
    }

    /* 6. Cria a thread Tempo Real já nascendo no Core 1 (SCHED_FIFO) */
    pthread_t rt_thread;
    pthread_attr_t rt_attr;
    cpu_set_t rt_cpuset;
    struct sched_param rt_param;

    CPU_ZERO(&rt_cpuset);
    CPU_SET(CORE_RT, &rt_cpuset);
    memset(&rt_param, 0, sizeof(rt_param));
    rt_param.sched_priority = RT_PRIORITY;

    pthread_attr_init(&rt_attr);
    pthread_attr_setstacksize(&rt_attr, RT_STACK_SIZE_BYTES);
    pthread_attr_setaffinity_np(&rt_attr, sizeof(rt_cpuset), &rt_cpuset);
    pthread_attr_setschedpolicy(&rt_attr, SCHED_FIFO);
    pthread_attr_setschedparam(&rt_attr, &rt_param);
    /* Obrigatório: sem PTHREAD_EXPLICIT_SCHED, o Linux ignora a política definida no attr */
    pthread_attr_setinheritsched(&rt_attr, PTHREAD_EXPLICIT_SCHED);

    err = pthread_create(&rt_thread, &rt_attr, rt_thread_fn, NULL);
    pthread_attr_destroy(&rt_attr);
    if (err != 0) {
        fprintf(stderr, "Erro ao criar thread RT (verifique root/CAP_SYS_NICE): %s\n", strerror(err));
        g_stop = 1;
        pthread_join(tel_thread, NULL);
        return EXIT_FAILURE;
    }

    printf("Sistema iniciado: RT no Core %d (SCHED_FIFO prio %d, T=%lld us) | Telemetria no Core %d\n",
           CORE_RT, RT_PRIORITY, (long long)(RT_PERIOD_NS / 1000LL), CORE_TELEMETRY);

    /* 7. Aguarda encerramento limpo */
    pthread_join(rt_thread, NULL);
    pthread_join(tel_thread, NULL);

    munlockall();
    return EXIT_SUCCESS;
}

