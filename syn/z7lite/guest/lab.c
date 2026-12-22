/* 这段程序跑在 486 的 Linux 里. ARM 只在虚拟 IDE 盘上交源码, 编译器和成品都在客机里执行. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define OFFSET (64*512)
#define SOURCE 8192
#define OUTPUT 4096
static int serial;

static uint32_t ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return (uint32_t)t.tv_sec*1000u+(uint32_t)t.tv_nsec/1000000u;
}

static uint32_t check(const void *buf,size_t len) {
    uint32_t v=2166136261u;
    const unsigned char *data=buf;
    while(len--) v=(v^*data++)*16777619u;
    return v;
}

static void say(const char *s) {
    puts(s);
    dprintf(serial,"%s\n",s);
}

static int execute(int compile,uint32_t *elapsed) {
    int status;
    uint32_t start=ms();
    pid_t child=fork();
    if(child<0) return -1;
    if(child==0) {
        // 输出先留在客机里. 不让慢串口, 显示刷新和网页轮询干扰本轮计时.
        int fd=open("output",O_CREAT|O_TRUNC|O_RDWR,0600);
        int input=open("/dev/null",O_RDONLY);
        if(fd<0 || input<0 || dup2(input,0)<0 || dup2(fd,1)<0 || dup2(fd,2)<0) _exit(126);
        close(fd);
        close(input);
        struct rlimit limit={4*1024*1024,4*1024*1024};
        setrlimit(RLIMIT_FSIZE,&limit);
        alarm(120);
        if(compile) execl("/bin/tcc","tcc","-static","-o","program","main.c",(char *)0);
        else execl("./program","program",(char *)0);
        perror("exec");
        _exit(127);
    }
    while(waitpid(child,&status,0)<0) {
        if(errno!=EINTR) return -1;
    }
    *elapsed=ms()-start;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128+WTERMSIG(status);
}

static void output(void) {
    char b[OUTPUT+2];
    int fd=open("output",O_RDONLY);
    if(fd<0) return;
    int n=read(fd,b,OUTPUT+1);
    close(fd);
    if(n<=0) return;
    // 串口给每段程序输出加个缩进, 和编译器的回执区分开.
    int truncated=n>OUTPUT;
    if(truncated) n=OUTPUT;
    for(int i=0;i<n;i++)
        if((unsigned char)b[i]<32 && b[i]!='\n' && b[i]!='\t') b[i]=' ';
    b[n]=0;
    char *s=b;
    while(*s) {
        char *next=strchr(s,'\n');
        if(next) *next++=0;
        printf("%s\n",s);
        dprintf(serial,"| %s\n",s);
        if(!next) break;
        s=next;
    }
    if(truncated) say("| ...");
}

static void run(uint32_t id,uint32_t hash,const char *src,unsigned len) {
    char line[128];
    uint32_t build=0,exec=0;
    uint32_t bytes=0;
    int rc=-1,result=-1;
    snprintf(line,sizeof line,"LAB START %u %08x %u",id,hash,len);
    say(line);
    unlink("program");
    int fd=open("main.c",O_CREAT|O_TRUNC|O_WRONLY,0600);
    int valid=fd>=0 && write(fd,src,len)==(ssize_t)len;
    if(fd>=0) close(fd);
    if(valid) {
        rc=execute(1,&build);
        output();
        struct stat st;
        if(!rc && stat("program",&st)==0 && st.st_size>0) {
            bytes=(uint32_t)st.st_size;
            result=execute(0,&exec);
            output();
        }
    }
    snprintf(line,sizeof line,"LAB DONE %u %08x %d %d %u %u %u",id,hash,rc,result,build,exec,bytes);
    say(line);
}

int main(void) {
    setvbuf(stdout,NULL,_IONBF,0);
    serial=open("/dev/ttyS0",O_WRONLY|O_NOCTTY|O_CLOEXEC);
    if(serial<0 || chdir("/tmp")) return 1;
    int disk;
    for(unsigned i=0;;i++) {
        disk=open("/dev/sda",O_RDONLY|O_CLOEXEC);
        if(disk>=0) break;
        if(i==99) { say("LAB ERROR disk"); return 1; }
        usleep(200000);
    }
    say("TinyCC / 486   tcc -static /queens.c -o /tmp/q && /tmp/q");
    say("LAB READY");
    uint32_t last=0;
    for(;;) {
        uint32_t hdr[4];
        char text[SOURCE];
        // 每次读前清掉 Linux 的块缓存, 发送端最后才写这一扇区的序号和校验值.
        if(ioctl(disk,BLKFLSBUF,0)<0 || pread(disk,hdr,sizeof hdr,OFFSET)!=sizeof hdr) {
            say("LAB ERROR read");
            return 1;
        }
        if(hdr[0]==0x4343375a && hdr[1]!=0 && hdr[1]!=last && hdr[2] && hdr[2]<=SOURCE &&
                pread(disk,text,hdr[2],OFFSET+512)==(ssize_t)hdr[2] && check(text,hdr[2])==hdr[3]) {
            last=hdr[1];
            run(last,hdr[3],text,hdr[2]);
        }
        usleep(250000);
    }
}
